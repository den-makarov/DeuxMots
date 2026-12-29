package account

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestBackupAndRestoreWhileUsed(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b := s.browser()
	b.signIn(alice)
	folder := filepath.Join(filepath.Dir(s.path), "backups")
	saved, err := Backup(s.path, folder, time.Now()) // The server is running and has unsaved journal pages.
	s.must(err)
	if !b.signedIn() {
		t.Error("backup disturbed the server")
	}
	for path, want := range map[string]os.FileMode{folder: 0o700, saved: 0o600} {
		if info, err := os.Stat(path); err != nil || info.Mode().Perm() != want {
			t.Errorf("%s: %v %v", path, info, err)
		}
	}
	s.must(s.store.Invite(ctx, "later@example.org"))
	if _, err := Restore(s.path, saved, time.Now()); !errors.Is(err, ErrInUse) {
		t.Fatalf("restore while the server runs returned %v", err)
	}
	if !b.signedIn() {
		t.Error("a refused restore disturbed the server")
	}
	s.must(s.store.Close())
	kept, err := Restore(s.path, saved, time.Now().Add(time.Second))
	s.must(err)
	s.store, err = Open(s.path)
	s.must(err)
	count := func(query string) (n int) {
		s.must(s.store.db.QueryRow(query).Scan(&n))
		return n
	}
	if count("SELECT COUNT(*) FROM users") != 1 || count("SELECT COUNT(*) FROM invitations") != 1 {
		t.Error("restored data differs from the backup")
	}
	if count("SELECT COUNT(*) FROM sessions") != 0 {
		t.Error("old sessions returned")
	}
	if info, _ := os.Stat(s.path); info.Mode().Perm() != 0o600 {
		t.Errorf("restored file has mode %v", info.Mode())
	}
	// The replaced database can be restored too.
	s.must(s.store.Close())
	_, err = Restore(s.path, kept, time.Now().Add(2*time.Second))
	s.must(err)
	s.store, err = Open(s.path)
	s.must(err)
	if count("SELECT COUNT(*) FROM invitations") != 2 {
		t.Error("the replaced database was not kept")
	}
	leftovers, _ := filepath.Glob(filepath.Join(filepath.Dir(s.path), ".*"))
	hidden, _ := filepath.Glob(filepath.Join(folder, ".*"))
	if len(leftovers)+len(hidden) != 0 {
		t.Errorf("temporary files remain: %v %v", leftovers, hidden)
	}
}

func TestDamagedFilesAreRefused(t *testing.T) {
	s := newSite(t)
	s.must(s.store.Invite(ctx, "a@example.org"))
	folder := t.TempDir()
	saved, err := Backup(s.path, folder, time.Now())
	s.must(err)
	s.must(s.store.Close())
	before, err := os.ReadFile(s.path)
	s.must(err)
	good, err := os.ReadFile(saved)
	s.must(err)
	damaged := append([]byte{}, good...)
	copy(damaged[len(damaged)/2:], strings.Repeat("x", 6000))
	for name, content := range map[string][]byte{"text": []byte("not a database, only some text"), "empty": {}, "cut": good[:len(good)/2], "damaged": damaged} {
		bad := filepath.Join(folder, name)
		s.must(os.WriteFile(bad, content, 0o600))
		if _, err := Restore(s.path, bad, time.Now()); err == nil {
			t.Errorf("%s was restored", name)
		}
	}
	if after, _ := os.ReadFile(s.path); string(after) != string(before) {
		t.Error("a refused restore changed the database")
	}
	// A damaged live database is moved aside, not deleted.
	s.must(os.WriteFile(s.path, []byte(strings.Repeat("broken ", 1000)), 0o600))
	kept, err := Restore(s.path, saved, time.Now())
	s.must(err)
	if raw, _ := os.ReadFile(kept); !strings.HasPrefix(string(raw), "broken") {
		t.Errorf("damaged database was not kept: %s", kept)
	}
	s.must(VerifyBackup(s.path))
	if _, err := Backup(filepath.Join(folder, "missing"), folder, time.Now()); err == nil {
		t.Error("backup of a missing database succeeded")
	}
}

func TestOldBackupsExpire(t *testing.T) {
	s := newSite(t)
	folder := t.TempDir()
	s.must(os.WriteFile(filepath.Join(folder, "notes.txt"), nil, 0o600))
	start := time.Now()
	for _, days := range []int{0, 1, 29, 30, 31} {
		_, err := Backup(s.path, folder, start.Add(time.Duration(days)*24*time.Hour))
		s.must(err)
	}
	entries, _ := os.ReadDir(folder)
	if len(entries) != 4 { // Days 29, 30 and 31, and the unrelated file. Day 1 is exactly 30 days old.
		t.Errorf("%d files remain", len(entries))
	}
}

func TestRestoreAccessChecklist(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, alice.Email))
	s.browser().signIn(alice)
	const pending = "pending@example.org"
	s.must(s.store.Invite(ctx, pending))
	saved, err := Backup(s.path, filepath.Join(filepath.Dir(s.path), "backups"), time.Now().Add(-time.Minute))
	s.must(err)
	s.must(s.store.DisableUser(ctx, alice.Email))
	s.must(s.store.RevokeInvite(ctx, pending))
	s.must(s.store.Close())

	var out strings.Builder
	handled, err := AdminFile(&out, s.path, []string{"restore", saved})
	s.must(err)
	if !handled || !strings.Contains(out.String(), "Before restarting") || !strings.Contains(out.String(), "revoke-invite") {
		t.Fatalf("missing reconciliation reminder: %s", out.String())
	}
	s.store, err = Open(s.path)
	s.must(err)
	run := func(args ...string) string {
		out.Reset()
		s.must(s.store.Admin(ctx, &out, args))
		return out.String()
	}
	if before := run("list-users"); !strings.Contains(before, "active") || !strings.Contains(before, " pending ") {
		t.Fatalf("expected the older permissions: %s", before)
	}
	run("disable-user", alice.Email)
	run("revoke-invite", pending)
	if after := run("list-users"); !strings.Contains(after, "disabled") || !strings.Contains(after, "revoked") {
		t.Fatalf("permissions were not reconciled: %s", after)
	}
}

// journaled copies a database whose newest invitation is only in the journal, as after a crash.
func journaled(t *testing.T) (path, backup string) {
	t.Helper()
	s := newSite(t)
	folder := t.TempDir()
	backup, err := Backup(s.path, filepath.Join(folder, "backups"), time.Now())
	s.must(err)
	s.must(s.store.Invite(ctx, "journal@example.org"))
	path = filepath.Join(folder, "users.sqlite")
	for _, suffix := range []string{"", "-wal"} {
		raw, err := os.ReadFile(s.path + suffix)
		s.must(err)
		s.must(os.WriteFile(path+suffix, raw, 0o600))
	}
	return path, backup
}

func TestRestoreNeverDropsTheJournal(t *testing.T) {
	path, backup := journaled(t)
	before, _ := os.ReadFile(path + "-wal")
	// The database cannot be written, but it is not damaged.
	if err := os.Chmod(path, 0o400); err != nil {
		t.Fatal(err)
	}
	if kept, err := Restore(path, backup, time.Now()); err == nil {
		t.Fatalf("restored although the current data could not be saved, kept %s", kept)
	}
	if after, _ := os.ReadFile(path + "-wal"); len(before) == 0 || string(after) != string(before) {
		t.Error("the journal changed")
	}
	// SQLite can rebuild a damaged main file from this complete journal.
	os.Chmod(path, 0o600)
	os.Remove(path + "-shm") // It copied the read-only mode.
	if err := os.WriteFile(path, []byte(strings.Repeat("broken ", 1000)), 0o600); err != nil {
		t.Fatal(err)
	}
	kept, err := Restore(path, backup, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	if raw, _ := os.ReadFile(kept); !strings.Contains(string(raw), "journal@example.org") {
		t.Error("the journal's data was not kept")
	}
	if err := VerifyBackup(path); err != nil {
		t.Error(err)
	}
	if _, err := os.Stat(path + "-wal"); err == nil {
		t.Error("the old journal stayed beside the new database")
	}
}

func TestJournalWithoutItsDatabaseIsMovedAside(t *testing.T) {
	path, backup := journaled(t)
	before, _ := os.ReadFile(path + "-wal")
	os.Remove(path)
	now := time.Now()
	if _, err := Restore(path, backup, now); err != nil {
		t.Fatal(err)
	}
	if after, _ := os.ReadFile(path + damagedMark + now.UTC().Format(backupLayout) + "-wal"); len(before) == 0 || string(after) != string(before) {
		t.Error("the journal was not kept")
	}
	if err := VerifyBackup(path); err != nil {
		t.Error(err)
	}
}

func TestRestoreSavesJournaledData(t *testing.T) {
	path, backup := journaled(t)
	kept, err := Restore(path, backup, time.Now().Add(time.Second))
	if err != nil {
		t.Fatal(err)
	}
	if raw, _ := os.ReadFile(kept); !strings.Contains(string(raw), "journal@example.org") {
		t.Error("the replaced database lost its newest record")
	}
}

func TestRestoreLeavesTheBackupFolderAlone(t *testing.T) {
	path, backup := journaled(t)
	folder := filepath.Dir(backup)
	os.Chmod(folder, 0o755)
	old := filepath.Join(folder, "users-20200101T000000.000Z.sqlite")
	os.Rename(backup, old)
	if _, err := Restore(path, old, time.Now()); err != nil {
		t.Fatal(err)
	}
	if info, _ := os.Stat(folder); info.Mode().Perm() != 0o755 {
		t.Error("the folder's mode changed")
	}
	if _, err := os.Stat(old); err != nil {
		t.Error("the restored copy was deleted")
	}
}

func TestAlteredBackupsAreRefused(t *testing.T) {
	for name, change := range map[string]string{
		"missing table": "DROP TABLE invitations",
		"added trigger": "CREATE TRIGGER t AFTER INSERT ON users BEGIN DELETE FROM sessions; END",
		"broken link":   "PRAGMA foreign_keys = 0; INSERT INTO identities (provider, subject, user_id, email, verified_at) VALUES ('google', 'x', 'nobody', 'x', 0)",
	} {
		_, backup := journaled(t)
		if err := VerifyBackup(backup); err != nil {
			t.Fatal(err)
		}
		db, err := openExisting(backup, "rw")
		if err == nil {
			_, err = db.Exec(change)
			db.Close()
		}
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		if err := VerifyBackup(backup); !errors.Is(err, errUnusable) {
			t.Errorf("%s: %v", name, err)
		}
	}
}

func TestAllCopiesExpire(t *testing.T) {
	path, _ := journaled(t)
	folder, now := filepath.Join(filepath.Dir(path), "backups"), time.Now()
	old, recent := now.Add(-backupLife).UTC().Format(backupLayout), now.Add(-time.Hour).UTC().Format(backupLayout)
	gone := []string{path + damagedMark + old, path + damagedMark + old + "-wal", filepath.Join(folder, ".partial-1"), filepath.Join(filepath.Dir(path), ".restore-1")}
	stay := []string{path + damagedMark + recent, filepath.Join(folder, ".partial-2"), path + damagedMark + "notes"}
	for _, name := range append(gone, stay...) {
		if err := os.WriteFile(name, nil, 0o600); err != nil {
			t.Fatal(err)
		}
	}
	for _, name := range gone[2:] {
		os.Chtimes(name, now, now.Add(-unfinishedLife))
	}
	if _, err := Backup(path, folder, now.Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	for _, name := range gone {
		if _, err := os.Stat(name); err == nil {
			t.Errorf("%s stayed", name)
		}
	}
	for _, name := range stay {
		if _, err := os.Stat(name); err != nil {
			t.Errorf("%s was deleted", name)
		}
	}
}
