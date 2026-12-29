// Package account manages invitations, users, sign-in and sessions.
package account

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"net/mail"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"
	"unicode"

	_ "modernc.org/sqlite" // SQLite driver without C code.
)

const (
	sessionLife = 30 * 24 * time.Hour
	// Session use is saved at most this often, so reading does not write on every request.
	sessionRefresh = time.Hour
)

var (
	// ErrDenied covers every refused sign-in. Callers must not tell people which rule applied.
	ErrDenied = errors.New("sign-in denied")
	// ErrNotFound means that no matching invitation or user exists.
	ErrNotFound = errors.New("not found")
)

// migrations run in order. Never edit a released entry; add a new one.
var migrations = []string{`
CREATE TABLE users (
	id           TEXT PRIMARY KEY,
	display_name TEXT NOT NULL,
	is_active    INTEGER NOT NULL DEFAULT 1,
	created_at   INTEGER NOT NULL
) STRICT;
CREATE TABLE invitations (
	id         TEXT PRIMARY KEY,
	email      TEXT NOT NULL UNIQUE,
	status     TEXT NOT NULL CHECK (status IN ('pending', 'accepted', 'revoked')),
	user_id    TEXT REFERENCES users(id) ON DELETE CASCADE,
	created_at INTEGER NOT NULL,
	updated_at INTEGER NOT NULL,
	CHECK ((status = 'accepted') = (user_id IS NOT NULL))
) STRICT;
CREATE TABLE identities (
	provider    TEXT NOT NULL,
	subject     TEXT NOT NULL,
	user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	email       TEXT NOT NULL,
	verified_at INTEGER NOT NULL,
	PRIMARY KEY (provider, subject)
) STRICT;
CREATE INDEX identities_user ON identities(user_id);
CREATE TABLE sessions (
	token_hash   TEXT PRIMARY KEY,
	user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
	created_at   INTEGER NOT NULL,
	last_seen_at INTEGER NOT NULL,
	expires_at   INTEGER NOT NULL
) STRICT;
CREATE INDEX sessions_user ON sessions(user_id);
-- Targets are random IDs, never email addresses, so the log can outlive a deleted account.
CREATE TABLE audit_events (
	id         INTEGER PRIMARY KEY,
	actor      TEXT NOT NULL,
	action     TEXT NOT NULL,
	target     TEXT NOT NULL,
	created_at INTEGER NOT NULL
) STRICT;
`}

// Store keeps personal data in one SQLite file, separate from dictionary releases.
type Store struct {
	db  *sql.DB
	now func() time.Time
}

// User is an account as its owner sees it.
type User struct {
	ID, Name, Email string
}

// Identity is a verified statement from a sign-in provider.
type Identity struct {
	Provider, Subject, Email, Name string
	EmailVerified                  bool
}

// Open creates or migrates the database. Only its owner can read the file.
func Open(path string) (*Store, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return nil, err
	}
	file, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o600)
	if err != nil {
		return nil, err
	}
	if err := errors.Join(file.Chmod(0o600), file.Close()); err != nil {
		return nil, err
	}
	options := url.Values{"_txlock": {"immediate"},
		"_pragma": {"busy_timeout(5000)", "foreign_keys(1)", "journal_mode(WAL)", "secure_delete(1)"}}
	name := url.URL{Scheme: "file", OmitHost: true, Path: path, RawQuery: options.Encode()}
	if !filepath.IsAbs(path) {
		name.Path, name.Opaque = "", (&url.URL{Path: path}).EscapedPath()
	}
	db, err := sql.Open("sqlite", name.String())
	if err != nil {
		return nil, err
	}
	store := &Store{db: db, now: time.Now}
	if err := store.migrate(); err != nil {
		db.Close()
		return nil, fmt.Errorf("user database: %w", err)
	}
	return store, nil
}

func (s *Store) Close() error { return s.db.Close() }

func (s *Store) migrate() error {
	return s.change(context.Background(), func(tx *sql.Tx) error {
		var version int
		if err := tx.QueryRow("PRAGMA user_version").Scan(&version); err != nil {
			return err
		}
		if version > len(migrations) {
			return errors.New("created by a newer version of DeuxMots")
		}
		for ; version < len(migrations); version++ {
			if _, err := tx.Exec(migrations[version]); err != nil {
				return err
			}
		}
		_, err := tx.Exec(fmt.Sprintf("PRAGMA user_version = %d", version))
		return err
	})
}

// change runs a transaction and keeps it only if every step succeeds.
func (s *Store) change(ctx context.Context, steps func(*sql.Tx) error) error {
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if err := steps(tx); err != nil {
		return err
	}
	return tx.Commit()
}

func (s *Store) audit(tx *sql.Tx, actor, action, target string) error {
	_, err := tx.Exec("INSERT INTO audit_events (actor, action, target, created_at) VALUES (?, ?, ?, ?)",
		actor, action, target, s.now().Unix())
	return err
}

// SignIn returns a new session token for a known identity, or activates a matching invitation.
// It is the only place that creates users.
func (s *Store) SignIn(ctx context.Context, who Identity) (token string, err error) {
	if who.Provider == "" || who.Subject == "" {
		return "", ErrDenied
	}
	err = s.change(ctx, func(tx *sql.Tx) error {
		var user string
		var active bool
		err := tx.QueryRow(`SELECT u.id, u.is_active FROM identities i JOIN users u ON u.id = i.user_id
			WHERE i.provider = ? AND i.subject = ?`, who.Provider, who.Subject).Scan(&user, &active)
		switch {
		case errors.Is(err, sql.ErrNoRows):
			if user, err = s.activate(tx, who); err != nil {
				return err
			}
		case err != nil:
			return err
		case !active:
			return ErrDenied
		}
		token, err = s.newSession(tx, user)
		return err
	})
	if err != nil {
		return "", err
	}
	return token, nil
}

func (s *Store) activate(tx *sql.Tx, who Identity) (string, error) {
	email, err := normalizeEmail(who.Email)
	if err != nil || !who.EmailVerified {
		return "", ErrDenied
	}
	var invitation string
	err = tx.QueryRow("SELECT id FROM invitations WHERE email = ? AND status = 'pending'", email).Scan(&invitation)
	if errors.Is(err, sql.ErrNoRows) {
		return "", ErrDenied
	} else if err != nil {
		return "", err
	}
	name := strings.TrimSpace(who.Name)
	if name == "" {
		name, _, _ = strings.Cut(email, "@")
	}
	user, now := newID(), s.now().Unix()
	if _, err := tx.Exec("INSERT INTO users (id, display_name, created_at) VALUES (?, ?, ?)", user, name, now); err != nil {
		return "", err
	}
	if _, err := tx.Exec("INSERT INTO identities (provider, subject, user_id, email, verified_at) VALUES (?, ?, ?, ?, ?)",
		who.Provider, who.Subject, user, email, now); err != nil {
		return "", err
	}
	if _, err := tx.Exec("UPDATE invitations SET status = 'accepted', user_id = ?, updated_at = ? WHERE id = ?",
		user, now, invitation); err != nil {
		return "", err
	}
	return user, s.audit(tx, user, "activate", user)
}

func (s *Store) newSession(tx *sql.Tx, user string) (string, error) {
	raw := make([]byte, 32)
	rand.Read(raw) // Never fails: the program stops if the system has no randomness.
	token, now := base64.RawURLEncoding.EncodeToString(raw), s.now()
	if _, err := tx.Exec("DELETE FROM sessions WHERE expires_at <= ?", now.Unix()); err != nil {
		return "", err
	}
	_, err := tx.Exec("INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?, ?)",
		hash(token), user, now.Unix(), now.Unix(), now.Add(sessionLife).Unix())
	return token, err
}

// Session returns the user of a valid token. Renewed means that the browser cookie should be extended.
func (s *Store) Session(ctx context.Context, token string) (user *User, renewed bool, err error) {
	var found User
	var seen int64
	now := s.now()
	err = s.db.QueryRowContext(ctx, `SELECT u.id, u.display_name, s.last_seen_at,
			COALESCE((SELECT email FROM identities WHERE user_id = u.id ORDER BY verified_at LIMIT 1), '')
		FROM sessions s JOIN users u ON u.id = s.user_id
		WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1`, hash(token), now.Unix()).
		Scan(&found.ID, &found.Name, &seen, &found.Email)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, false, ErrNotFound
	} else if err != nil {
		return nil, false, err
	}
	if now.Unix()-seen < int64(sessionRefresh/time.Second) {
		return &found, false, nil
	}
	_, err = s.db.ExecContext(ctx, "UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
		now.Unix(), now.Add(sessionLife).Unix(), hash(token))
	return &found, err == nil, err
}

// SignOut ends one session. An unknown token is not an error.
func (s *Store) SignOut(ctx context.Context, token string) error {
	_, err := s.db.ExecContext(ctx, "DELETE FROM sessions WHERE token_hash = ?", hash(token))
	return err
}

// SignOutEverywhere ends every session of the user.
func (s *Store) SignOutEverywhere(ctx context.Context, user string) error {
	_, err := s.db.ExecContext(ctx, "DELETE FROM sessions WHERE user_id = ?", user)
	return err
}

func hash(token string) string {
	sum := sha256.Sum256([]byte(token))
	return hex.EncodeToString(sum[:])
}

// newID returns a random UUID (version 4).
func newID() string {
	var b [16]byte
	rand.Read(b[:])
	b[6], b[8] = b[6]&0x0f|0x40, b[8]&0x3f|0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[:4], b[4:6], b[6:8], b[8:10], b[10:])
}

func normalizeEmail(raw string) (string, error) {
	// Some other letters become ASCII in lower case, so two different addresses could look the same.
	ascii := !strings.ContainsFunc(raw, func(r rune) bool { return r > unicode.MaxASCII })
	raw = strings.ToLower(strings.TrimSpace(raw))
	parsed, err := mail.ParseAddress(raw)
	if err != nil || parsed.Address != raw || !ascii {
		return "", fmt.Errorf("invalid email address %q", raw)
	}
	return raw, nil
}
