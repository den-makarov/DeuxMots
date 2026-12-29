package account

import (
	"database/sql"
	"errors"
	"fmt"
	"io"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"modernc.org/sqlite"
	sqlite3 "modernc.org/sqlite/lib"
)

const (
	// Backups contain personal data. Deleting them after this time also ends the last copy of a
	// deleted account.
	backupLife   = 30 * 24 * time.Hour
	backupLayout = "20060102T150405.000Z"
	damagedMark  = ".damaged-"
	// An interrupted command can leave an unfinished copy.
	unfinishedLife = 24 * time.Hour
)

var backupName = regexp.MustCompile(`^users-(\d{8}T\d{6}\.\d{3}Z)\.sqlite$`)

// ErrInUse means that another program has the database open.
var ErrInUse = errors.New("the user database is in use; stop the server first")

var errUnusable = errors.New("not a usable user database")

// Backup writes a checked copy of the database into a private directory and removes copies older
// than 30 days. The server may keep running. It never migrates the database.
func Backup(path, directory string, now time.Time) (string, error) {
	if err := os.MkdirAll(directory, 0o700); err != nil {
		return "", err
	}
	if err := os.Chmod(directory, 0o700); err != nil {
		return "", err
	}
	target, err := save(path, directory, now)
	if err != nil {
		return "", err
	}
	return target, expire(path, directory, now)
}

// save writes a checked copy and changes nothing else.
func save(path, directory string, now time.Time) (string, error) {
	db, err := openExisting(path, "rw")
	if err != nil {
		return "", err
	}
	defer db.Close()
	target := filepath.Join(directory, "users-"+now.UTC().Format(backupLayout)+".sqlite")
	if _, err := os.Stat(target); err == nil {
		return "", fmt.Errorf("%s already exists", target)
	}
	partial, err := os.CreateTemp(directory, ".partial-*") // Readable by the owner only.
	if err != nil {
		return "", err
	}
	defer os.Remove(partial.Name())
	defer partial.Close()
	if _, err := db.Exec("VACUUM INTO ?", partial.Name()); err != nil {
		return "", err
	}
	if err := VerifyBackup(partial.Name()); err != nil {
		return "", err
	}
	if err := partial.Sync(); err != nil {
		return "", err
	}
	if err := os.Rename(partial.Name(), target); err != nil {
		return "", err
	}
	return target, nil
}

// expire deletes old backups, databases that a restore moved aside and unfinished copies.
func expire(path, directory string, now time.Time) error {
	if err := expireBackups(directory, now); err != nil {
		return err
	}
	for pattern, life := range map[string]time.Duration{
		filepath.Join(directory, ".partial-*"):          unfinishedLife,
		filepath.Join(filepath.Dir(path), ".restore-*"): unfinishedLife,
	} {
		names, err := filepath.Glob(pattern)
		if err != nil {
			return err
		}
		for _, name := range names {
			info, err := os.Lstat(name)
			if err == nil && now.Sub(info.ModTime()) >= life {
				err = os.Remove(name)
			}
			if err != nil && !errors.Is(err, os.ErrNotExist) {
				return err
			}
		}
	}
	names, err := filepath.Glob(path + damagedMark + "*")
	if err != nil {
		return err
	}
	for _, name := range names {
		stamp := strings.TrimSuffix(strings.TrimSuffix(strings.TrimPrefix(name, path+damagedMark), "-wal"), "-shm")
		if made, err := time.Parse(backupLayout, stamp); err == nil && now.Sub(made) >= backupLife {
			if err := os.Remove(name); err != nil {
				return err
			}
		}
	}
	return nil
}

func expireBackups(directory string, now time.Time) error {
	entries, err := os.ReadDir(directory)
	if err != nil {
		return err
	}
	for _, entry := range entries {
		match := backupName.FindStringSubmatch(entry.Name())
		if match == nil {
			continue
		}
		made, err := time.Parse(backupLayout, match[1])
		if err == nil && now.Sub(made) >= backupLife {
			err = os.Remove(filepath.Join(directory, entry.Name()))
		}
		if err != nil {
			return err
		}
	}
	return nil
}

// VerifyBackup checks that a file is an intact user database that this version can use.
func VerifyBackup(path string) error {
	db, err := openExisting(path, "ro")
	if err != nil {
		return err
	}
	defer db.Close()
	var result string
	if err := db.QueryRow("PRAGMA integrity_check").Scan(&result); err != nil {
		return err
	}
	if result != "ok" {
		return fmt.Errorf("%w: %s", errUnusable, result)
	}
	var version int
	if err := db.QueryRow("PRAGMA user_version").Scan(&version); err != nil {
		return err
	}
	if version < 1 || version > len(migrations) {
		return fmt.Errorf("%w: not of this or an earlier version", errUnusable)
	}
	want, err := sql.Open("sqlite", ":memory:")
	if err != nil {
		return err
	}
	defer want.Close()
	want.SetMaxOpenConns(1) // Each connection would get its own empty database.
	for _, step := range migrations[:version] {
		if _, err := want.Exec(step); err != nil {
			return err
		}
	}
	expected, err := structure(want)
	if err != nil {
		return err
	}
	if got, err := structure(db); err != nil {
		return err
	} else if got != expected {
		return fmt.Errorf("%w: tables differ from version %d", errUnusable, version)
	}
	var broken int
	if err := db.QueryRow("SELECT COUNT(*) FROM pragma_foreign_key_check").Scan(&broken); err != nil {
		return err
	}
	if broken != 0 {
		return fmt.Errorf("%w: %d records point to missing ones", errUnusable, broken)
	}
	return nil
}

// structure describes all tables, indexes and triggers.
func structure(db *sql.DB) (all string, err error) {
	err = db.QueryRow(`SELECT COALESCE(group_concat(line, char(10)), '') FROM (SELECT type || ' ' || name || ' ' || COALESCE(sql, '') AS line
		FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name)`).Scan(&all)
	return all, err
}

// Restore replaces the database with a backup. The server must be stopped. The replaced database
// is kept: in the backup's directory, or next to the original if it is unreadable. Everyone has to sign in again,
// so that sessions ended since the backup do not return.
func Restore(path, backup string, now time.Time) (kept string, err error) {
	if err := VerifyBackup(backup); err != nil {
		return "", err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return "", err
	}
	staged, err := stage(path, backup)
	if err != nil {
		return "", err
	}
	defer os.Remove(staged)
	aside, move := path+damagedMark+now.UTC().Format(backupLayout), false
	if _, err := os.Stat(path); err == nil {
		err := release(path)
		if err == nil {
			kept, err = save(path, filepath.Dir(backup), now)
		}
		// A full disk or a missing permission says nothing about the data. Only a database that cannot
		// be used is moved aside without a checked copy.
		if err != nil && !unusable(err) {
			return "", fmt.Errorf("nothing was changed: %w", err)
		} else if err != nil {
			kept, move = aside, true
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", err
	}
	// A journal may hold saved data and would damage the new database, so it moves with its file.
	for _, suffix := range []string{"-wal", "-shm"} {
		if err := os.Rename(path+suffix, aside+suffix); err != nil && !errors.Is(err, os.ErrNotExist) {
			return "", err
		}
	}
	if move {
		if err := os.Rename(path, aside); err != nil {
			return "", err
		}
	}
	return kept, os.Rename(staged, path)
}

// unusable reports whether the file itself is at fault: damaged, or not of a known version.
func unusable(err error) bool {
	var failure *sqlite.Error
	if errors.As(err, &failure) {
		code := failure.Code() & 0xff
		return code == sqlite3.SQLITE_CORRUPT || code == sqlite3.SQLITE_NOTADB
	}
	return errors.Is(err, errUnusable)
}

// stage copies the backup next to the database and removes its sessions.
func stage(path, backup string) (string, error) {
	from, err := os.Open(backup)
	if err != nil {
		return "", err
	}
	defer from.Close()
	to, err := os.CreateTemp(filepath.Dir(path), ".restore-*")
	if err != nil {
		return "", err
	}
	_, err = io.Copy(to, from)
	if err = errors.Join(err, to.Sync(), to.Close()); err == nil {
		var db *sql.DB
		if db, err = openExisting(to.Name(), "rw"); err == nil {
			_, err = db.Exec("DELETE FROM sessions")
			err = errors.Join(err, db.Close())
		}
	}
	if err != nil {
		os.Remove(to.Name())
		return "", err
	}
	return to.Name(), nil
}

// release proves that nobody else has the database open and folds its journal into the main file.
func release(path string) error {
	db, err := openExisting(path, "rw")
	if err != nil {
		return err
	}
	defer db.Close()
	var mode string
	err = db.QueryRow("PRAGMA journal_mode = DELETE").Scan(&mode)
	var failure *sqlite.Error
	if errors.As(err, &failure) && failure.Code()&0xff == sqlite3.SQLITE_BUSY || err == nil && mode != "delete" {
		return ErrInUse
	}
	return err
}

func openExisting(path, mode string) (*sql.DB, error) {
	absolute, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	if _, err := os.Stat(absolute); err != nil {
		return nil, err
	}
	name := url.URL{Scheme: "file", OmitHost: true, Path: absolute,
		RawQuery: url.Values{"mode": {mode}, "_pragma": {"busy_timeout(2000)"}}.Encode()}
	db, err := sql.Open("sqlite", name.String())
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(1)
	return db, nil
}
