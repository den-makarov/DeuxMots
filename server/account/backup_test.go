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
