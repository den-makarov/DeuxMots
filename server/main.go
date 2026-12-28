// Command server runs the DeuxMots practice app and its read-only release API. Accounts are optional.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"syscall"
	"time"

	"github.com/den-makarov/DeuxMots/server/account"
	"github.com/den-makarov/DeuxMots/server/catalog"
)

func main() {
	if len(os.Args) > 1 && os.Args[1] == "admin" {
		if err := admin(os.Args[2:]); err != nil {
			fmt.Fprintln(os.Stderr, "DeuxMots admin:", err)
			os.Exit(1)
		}
		return
	}
	releases := flag.String("releases", "data/local/releases", "directory with published releases")
	host := flag.String("host", "127.0.0.1", "address to listen on")
	port := flag.Int("port", 8001, "port to listen on")
	check := flag.Bool("check", false, "verify the current release and settings, then exit")
	accounts := flag.String("accounts-db", "", "user database; enables accounts when set")
	demo := flag.String("demo-groups", "", "file with the group IDs that guests may practice")
	flag.Parse()
	if err := run(*releases, *host, *port, *check, *accounts, *demo); err != nil {
		fmt.Fprintln(os.Stderr, "DeuxMots server:", err)
		os.Exit(1)
	}
}

// admin runs one account command against the user database.
func admin(args []string) error {
	flags := flag.NewFlagSet("admin", flag.ContinueOnError)
	path := flags.String("db", "", "user database")
	flags.Usage = func() {
		fmt.Fprint(flags.Output(), "Usage: deuxmots-server admin --db FILE COMMAND\n", account.AdminUsage)
	}
	if err := flags.Parse(args); err != nil {
		return err
	}
	if *path == "" {
		return errors.New("--db is required")
	}
	if handled, err := account.AdminFile(os.Stdout, *path, flags.Args()); handled {
		return err
	}
	store, err := account.Open(*path)
	if err != nil {
		return err
	}
	defer store.Close()
	return store.Admin(context.Background(), os.Stdout, flags.Args())
}

// restrict limits guests to the demonstration groups named in a file. Without it every group is locked.
func restrict(practice *catalog.Handler, release *catalog.Release, path string, signIn *account.Handler) error {
	var demo []string
	if path != "" {
		file, err := os.Open(path)
		if err != nil {
			return err
		}
		defer file.Close()
		if demo, err = catalog.ReadDemoGroups(file); err != nil {
			return err
		}
	}
	missing, err := practice.Restrict(release, demo, func(w http.ResponseWriter, r *http.Request) (bool, error) {
		user, err := signIn.User(w, r)
		return user != nil, err
	})
	if err != nil {
		return err
	}
	for _, id := range missing {
		slog.Error("demonstration group is not in this release and stays locked", "group", id)
	}
	slog.Info("accounts are on", "demonstration groups", len(demo)-len(missing))
	return nil
}

func run(releases, host string, port int, check bool, accounts, demo string) error {
	if ip := net.ParseIP(host); accounts != "" && host != "localhost" && (ip == nil || !ip.IsLoopback()) {
		return errors.New("with accounts, listen on 127.0.0.1 and put an HTTPS proxy in front")
	}
	store := catalog.NewStore(releases)
	current, err := store.Current()
	if err != nil {
		return err
	}
	practice, err := catalog.NewHandler(store, os.DirFS(filepath.Join(releases, current.ID, "static")))
	if err != nil {
		return err
	}
	if check && accounts != "" {
		// Check the settings with an empty database. Opening the real one could migrate it.
		folder, err := os.MkdirTemp("", "deuxmots-check-")
		if err != nil {
			return err
		}
		defer os.RemoveAll(folder)
		accounts = filepath.Join(folder, "users.sqlite")
	}
	var handler http.Handler = practice
	if accounts != "" {
		users, err := account.Open(accounts)
		if err != nil {
			return err
		}
		defer users.Close()
		signIn, err := account.NewHandler(users, account.Config{BaseURL: os.Getenv("DEUXMOTS_BASE_URL"),
			ClientID: os.Getenv("DEUXMOTS_GOOGLE_CLIENT_ID"), ClientSecret: os.Getenv("DEUXMOTS_GOOGLE_CLIENT_SECRET"),
			Issuer: os.Getenv("DEUXMOTS_TEST_ISSUER"), KnownGroup: store.HasGroup}, practice)
		if err != nil {
			return err
		}
		if err := restrict(practice, current, demo, signIn); err != nil {
			return err
		}
		handler = signIn
	} else if demo != "" {
		return errors.New("--demo-groups needs --accounts-db")
	}
	if check {
		return nil
	}
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second,
		WriteTimeout: 60 * time.Second, IdleTimeout: 2 * time.Minute}
	listener, err := net.Listen("tcp", net.JoinHostPort(host, strconv.Itoa(port)))
	if err != nil {
		return err
	}
	slog.Info("DeuxMots is ready", "address", listener.Addr().String(), "release", current.ID[:8])

	stop, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	failed := make(chan error, 1)
	go func() { failed <- server.Serve(listener) }()
	select {
	case err := <-failed:
		return err
	case <-stop.Done():
	}
	// Let requests in progress finish.
	limit, done := context.WithTimeout(context.Background(), 10*time.Second)
	defer done()
	if err := server.Shutdown(limit); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return err
	}
	return nil
}
