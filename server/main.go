// Command server runs the DeuxMots practice app and its read-only release API.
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

	"github.com/den-makarov/DeuxMots/server/catalog"
)

func main() {
	releases := flag.String("releases", "data/local/releases", "directory with published releases")
	host := flag.String("host", "127.0.0.1", "address to listen on")
	port := flag.Int("port", 8001, "port to listen on")
	check := flag.Bool("check", false, "verify the current release and exit")
	flag.Parse()
	if err := run(*releases, net.JoinHostPort(*host, strconv.Itoa(*port)), *check); err != nil {
		fmt.Fprintln(os.Stderr, "DeuxMots server:", err)
		os.Exit(1)
	}
}

func run(releases, address string, check bool) error {
	store := catalog.NewStore(releases)
	current, err := store.Current()
	if err != nil {
		return err
	}
	handler, err := catalog.NewHandler(store, os.DirFS(filepath.Join(releases, current.ID, "static")))
	if err != nil {
		return err
	}
	if check {
		return nil
	}
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second,
		WriteTimeout: 60 * time.Second, IdleTimeout: 2 * time.Minute}
	listener, err := net.Listen("tcp", address)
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
