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
	"time"

	"modernc.org/sqlite"
	sqlite3 "modernc.org/sqlite/lib"
)

const (
	// Backups contain personal data. Deleting them after this time also ends the last copy of a
	// deleted account.
	backupLife   = 30 * 24 * time.Hour
	backupLayout = "20060102T150405.000Z"
)

var backupName = regexp.MustCompile(`^users-(\d{8}T\d{6}\.\d{3}Z)\.sqlite$`)

// ErrInUse means that another program has the database open.
var ErrInUse = errors.New("the user database is in use; stop the server first")

// Backup writes a checked copy of the database into a private directory and removes copies older
// than 30 days. The server may keep running. It never migrates the database.
func Backup(path, directory string, now time.Time) (string, error) {
	if err := os.MkdirAll(directory, 0o700); err != nil {
		return "", err
	}
	if err := os.Chmod(directory, 0o700); err != nil {
		return "", err
	}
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
	return target, expire(directory, now)
}

func expire(directory string, now time.Time) error {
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
		return fmt.Errorf("damaged database: %s", result)
	}
	var version, tables int
	if err := db.QueryRow("SELECT (SELECT user_version FROM pragma_user_version), COUNT(*) FROM sqlite_schema WHERE name IN ('users', 'sessions')").
		Scan(&version, &tables); err != nil {
		return err
	}
	if version < 1 || version > len(migrations) || tables != 2 {
		return errors.New("not a user database of this or an earlier version")
	}
	return nil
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
	if _, err := os.Stat(path); err == nil {
		err := release(path)
		if errors.Is(err, ErrInUse) {
			return "", err
		}
		if err == nil {
			kept, err = Backup(path, filepath.Dir(backup), now)
		}
		if err != nil { // Damaged, or from a newer version.
			kept = path + ".damaged-" + now.UTC().Format(backupLayout)
			if err := os.Rename(path, kept); err != nil {
				return "", err
			}
		}
		// Left-over journals belong to the replaced file and would damage the new one.
		for _, suffix := range []string{"-wal", "-shm"} {
			if err := os.Remove(path + suffix); err != nil && !errors.Is(err, os.ErrNotExist) {
				return "", err
			}
		}
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", err
	}
	return kept, os.Rename(staged, path)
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
