package account

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"io"
	"text/tabwriter"
	"time"
)

const admin = "admin"

// AdminUsage lists the commands accepted by Admin.
const AdminUsage = `Commands:
  invite EMAIL            allow this address to create an account
  revoke-invite EMAIL     withdraw an unused invitation
  disable-user EMAIL|ID   end access on every device and keep the data
  restore-user EMAIL|ID   allow a disabled user to sign in again
  delete-user ID          permanently delete a user and all personal data
  list-users              show invitations and users
  stats                   show totals only
  backup DIRECTORY        save a checked copy and delete copies older than 30 days
  verify-backup FILE      check a copy without changing anything
  restore FILE            replace the database with a copy; stop the server first
`

// AdminFile runs the commands that work on database files instead of an open database. It reports
// whether the command was one of them.
func AdminFile(out io.Writer, path string, args []string) (handled bool, err error) {
	if len(args) == 0 || args[0] != "backup" && args[0] != "verify-backup" && args[0] != "restore" {
		return false, nil
	}
	if len(args) != 2 {
		return true, fmt.Errorf("%s needs exactly one value\n%s", args[0], AdminUsage)
	}
	switch args[0] {
	case "backup":
		saved, err := Backup(path, args[1], time.Now())
		if err == nil {
			fmt.Fprintln(out, "Saved", saved)
		}
		return true, err
	case "verify-backup":
		err := VerifyBackup(args[1])
		if err == nil {
			fmt.Fprintln(out, "The copy is intact")
		}
		return true, err
	default:
		kept, err := Restore(path, args[1], time.Now())
		if err != nil {
			return true, err
		}
		if kept != "" {
			fmt.Fprintln(out, "Kept the replaced database as", kept)
		}
		fmt.Fprintln(out, "Restored. Everyone has to sign in again. Before restarting, run list-users and reconcile access changes since the backup (disable-user, delete-user, revoke-invite).")
		return true, nil
	}
}

// Admin runs one administration command.
func (s *Store) Admin(ctx context.Context, out io.Writer, args []string) error {
	if len(args) == 0 {
		return errors.New("no command given\n" + AdminUsage)
	}
	command, args := args[0], args[1:]
	single := map[string]func(context.Context, string) error{"invite": s.Invite, "revoke-invite": s.RevokeInvite,
		"disable-user": s.DisableUser, "restore-user": s.RestoreUser, "delete-user": s.DeleteUser}
	if run, ok := single[command]; ok {
		if len(args) != 1 {
			return fmt.Errorf("%s needs exactly one value\n%s", command, AdminUsage)
		}
		if err := run(ctx, args[0]); err != nil {
			return fmt.Errorf("%s: %w", command, err)
		}
		fmt.Fprintln(out, "Done:", command)
		return nil
	}
	if len(args) == 0 && command == "list-users" {
		return s.list(ctx, out)
	}
	if len(args) == 0 && command == "stats" {
		return s.stats(ctx, out)
	}
	return fmt.Errorf("unknown command %q\n%s", command, AdminUsage)
}

// Invite allows an address to activate an account. It also renews a revoked invitation.
func (s *Store) Invite(ctx context.Context, address string) error {
	email, err := normalizeEmail(address)
	if err != nil {
		return err
	}
	return s.change(ctx, func(tx *sql.Tx) error {
		now := s.now().Unix()
		var id string
		err := tx.QueryRow(`INSERT INTO invitations (id, email, status, created_at, updated_at) VALUES (?, ?, 'pending', ?, ?)
			ON CONFLICT (email) DO UPDATE SET status = 'pending', updated_at = excluded.updated_at WHERE status = 'revoked'
			RETURNING id`, newID(), email, now, now).Scan(&id)
		if errors.Is(err, sql.ErrNoRows) {
			return errors.New("this address is already invited")
		} else if err != nil {
			return err
		}
		return s.audit(tx, admin, "invite", id)
	})
}

// RevokeInvite withdraws an invitation that nobody has used.
func (s *Store) RevokeInvite(ctx context.Context, address string) error {
	email, err := normalizeEmail(address)
	if err != nil {
		return err
	}
	return s.change(ctx, func(tx *sql.Tx) error {
		var id string
		err := tx.QueryRow("UPDATE invitations SET status = 'revoked', updated_at = ? WHERE email = ? AND status = 'pending' RETURNING id",
			s.now().Unix(), email).Scan(&id)
		if errors.Is(err, sql.ErrNoRows) {
			return fmt.Errorf("unused invitation %w", ErrNotFound)
		} else if err != nil {
			return err
		}
		return s.audit(tx, admin, "revoke-invite", id)
	})
}

// DisableUser ends every session and refuses new ones. Personal data stays.
func (s *Store) DisableUser(ctx context.Context, who string) error {
	return s.setActive(ctx, who, false, "disable-user")
}

// RestoreUser allows a disabled user to sign in again.
func (s *Store) RestoreUser(ctx context.Context, who string) error {
	return s.setActive(ctx, who, true, "restore-user")
}

func (s *Store) setActive(ctx context.Context, who string, active bool, action string) error {
	return s.change(ctx, func(tx *sql.Tx) error {
		id, err := findUser(tx, who)
		if err != nil {
			return err
		}
		if _, err := tx.Exec("UPDATE users SET is_active = ? WHERE id = ?", active, id); err != nil {
			return err
		}
		if !active {
			if _, err := tx.Exec("DELETE FROM sessions WHERE user_id = ?", id); err != nil {
				return err
			}
		}
		return s.audit(tx, admin, action, id)
	})
}

// DeleteUser removes the user with all personal data, including the invitation. It accepts only an
// ID, so a mistyped address cannot delete someone.
func (s *Store) DeleteUser(ctx context.Context, id string) error {
	err := s.change(ctx, func(tx *sql.Tx) error {
		result, err := tx.Exec("DELETE FROM users WHERE id = ?", id)
		if err != nil {
			return err
		}
		if n, err := result.RowsAffected(); err != nil {
			return err
		} else if n == 0 {
			return fmt.Errorf("user ID %w", ErrNotFound)
		}
		return s.audit(tx, admin, "delete-user", id)
	})
	if err != nil {
		return err
	}
	// Without this step the old text stays in the database files until the server stops.
	var busy, pages, moved int
	if err := s.db.QueryRowContext(ctx, "PRAGMA wal_checkpoint(TRUNCATE)").Scan(&busy, &pages, &moved); err != nil || busy != 0 {
		return errors.Join(errors.New("the user is deleted, but traces stay in the database files until the server restarts"), err)
	}
	return nil
}

func findUser(tx *sql.Tx, who string) (string, error) {
	email, _ := normalizeEmail(who)
	var id string
	err := tx.QueryRow("SELECT u.id FROM users u LEFT JOIN invitations i ON i.user_id = u.id WHERE u.id = ? OR i.email = ?",
		who, email).Scan(&id)
	if errors.Is(err, sql.ErrNoRows) {
		return "", fmt.Errorf("user %w", ErrNotFound)
	}
	return id, err
}

func (s *Store) list(ctx context.Context, out io.Writer) error {
	rows, err := s.db.QueryContext(ctx, `SELECT i.email, CASE WHEN u.id IS NULL THEN i.status WHEN u.is_active THEN 'active' ELSE 'disabled' END,
		i.updated_at, COALESCE(u.id, '-') FROM invitations i LEFT JOIN users u ON u.id = i.user_id ORDER BY i.email`)
	if err != nil {
		return err
	}
	defer rows.Close()
	table := tabwriter.NewWriter(out, 0, 0, 2, ' ', 0)
	fmt.Fprintln(table, "EMAIL\tSTATUS\tSINCE\tUSER ID")
	for rows.Next() {
		var email, status, id string
		var since int64
		if err := rows.Scan(&email, &status, &since, &id); err != nil {
			return err
		}
		fmt.Fprintf(table, "%s\t%s\t%s\t%s\n", email, status, time.Unix(since, 0).UTC().Format(time.DateOnly), id)
	}
	return errors.Join(rows.Err(), table.Flush())
}

func (s *Store) stats(ctx context.Context, out io.Writer) error {
	var active, disabled, pending, signedIn int
	err := s.db.QueryRowContext(ctx, `SELECT (SELECT COUNT(*) FROM users WHERE is_active), (SELECT COUNT(*) FROM users WHERE NOT is_active),
		(SELECT COUNT(*) FROM invitations WHERE status = 'pending'),
		(SELECT COUNT(DISTINCT user_id) FROM sessions WHERE expires_at > ?)`, s.now().Unix()).
		Scan(&active, &disabled, &pending, &signedIn)
	if err != nil {
		return err
	}
	fmt.Fprintf(out, "Active users: %d\nDisabled users: %d\nUnused invitations: %d\nUsers signed in: %d\n", active, disabled, pending, signedIn)
	return nil
}
