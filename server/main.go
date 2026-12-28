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
	check := flag.Bool("check", false, "verify the current release and exit")
	accounts := flag.String("accounts-db", "", "user database; enables accounts when set")
	flag.Parse()
	if err := run(*releases, *host, *port, *check, *accounts); err != nil {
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
	store, err := account.Open(*path)
	if err != nil {
		return err
	}
	defer store.Close()
	return store.Admin(context.Background(), os.Stdout, flags.Args())
}

func run(releases, host string, port int, check bool, accounts string) error {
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
	if check {
		return nil
	}
	var handler http.Handler = practice
	if accounts != "" {
		users, err := account.Open(accounts)
		if err != nil {
			return err
		}
		defer users.Close()
		handler, err = account.NewHandler(users, account.Config{BaseURL: os.Getenv("DEUXMOTS_BASE_URL"),
			ClientID: os.Getenv("DEUXMOTS_GOOGLE_CLIENT_ID"), ClientSecret: os.Getenv("DEUXMOTS_GOOGLE_CLIENT_SECRET"),
			Issuer: os.Getenv("DEUXMOTS_TEST_ISSUER")}, practice)
		if err != nil {
			return err
		}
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
