// Command proxy adds HTTPS in front of the DeuxMots server. It gets certificates from Let's Encrypt
// through a DNS record in Amazon Route 53, so the computer needs no access from the internet.
package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/caddyserver/certmagic"
	"github.com/libdns/route53"
)

var (
	domainName = regexp.MustCompile(`^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$`)
	zoneID     = regexp.MustCompile(`^Z[A-Z0-9]+$`)
)

type config struct {
	domain, zone, authority, storage string
	upstream                         *url.URL
	resolvers                        []string
	roots                            *x509.CertPool // Only for tests. Nil means the system's.
}

func readConfig(get func(string) string) (config, error) {
	c := config{domain: get("DEUXMOTS_DOMAIN"), zone: get("DEUXMOTS_HOSTED_ZONE_ID"), authority: get("DEUXMOTS_ACME_CA"),
		storage: get("STATE_DIRECTORY"), resolvers: []string{"1.1.1.1:53", "8.8.8.8:53"}}
	if !domainName.MatchString(c.domain) {
		return c, errors.New("DEUXMOTS_DOMAIN must be a name such as words.example.org")
	}
	if !zoneID.MatchString(c.zone) {
		return c, errors.New("DEUXMOTS_HOSTED_ZONE_ID must be the ID of the Route 53 hosted zone, which starts with Z")
	}
	if get("AWS_ACCESS_KEY_ID") == "" || get("AWS_SECRET_ACCESS_KEY") == "" {
		return c, errors.New("AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY are required")
	}
	switch c.authority {
	case "":
		c.authority = certmagic.LetsEncryptProductionCA
	case "staging":
		c.authority = certmagic.LetsEncryptStagingCA
	default:
		return c, errors.New("DEUXMOTS_ACME_CA must be staging or absent")
	}
	port, err := strconv.Atoi(get("DEUXMOTS_PORT"))
	if err != nil || port < 1 || port > 65535 {
		return c, errors.New("DEUXMOTS_PORT must be the port of the DeuxMots server")
	}
	c.upstream = &url.URL{Scheme: "http", Host: net.JoinHostPort("127.0.0.1", strconv.Itoa(port))}
	return c, nil
}

// certificates gets the certificate in the background and renews it. Failures are retried with
// growing pauses, which respects the limits of Let's Encrypt.
func certificates(ctx context.Context, c config) (*tls.Config, error) {
	var manager *certmagic.Config
	cache := certmagic.NewCache(certmagic.CacheOptions{
		GetConfigForCert: func(certmagic.Certificate) (*certmagic.Config, error) { return manager, nil }})
	// Test and real certificates are stored apart by authority.
	manager = certmagic.New(cache, certmagic.Config{Storage: &certmagic.FileStorage{Path: filepath.Join(c.storage, "certificates")}})
	manager.Issuers = []certmagic.Issuer{certmagic.NewACMEIssuer(manager, certmagic.ACMEIssuer{
		CA: c.authority, Agreed: true, TrustedRoots: c.roots,
		// Only DNS is used. The other methods need access from the internet.
		DisableHTTPChallenge: true, DisableTLSALPNChallenge: true,
		DNS01Solver: &certmagic.DNS01Solver{DNSManager: certmagic.DNSManager{
			DNSProvider: &route53.Provider{HostedZoneID: c.zone}, Resolvers: c.resolvers}},
	})}
	go keepTrying(ctx, time.Hour, func() error {
		// This does nothing if a certificate is stored. Otherwise it retries with growing pauses, but
		// some errors end it.
		if err := manager.ObtainCertAsync(ctx, c.domain); err != nil {
			return err
		}
		return manager.ManageAsync(ctx, []string{c.domain}) // Load it and renew it from now on.
	})
	settings := manager.TLSConfig()
	settings.NextProtos = []string{"h2", "http/1.1"}
	return settings, nil
}

// keepTrying repeats a step until it succeeds. An hour between tries respects the limits of Let's Encrypt.
func keepTrying(ctx context.Context, pause time.Duration, step func() error) {
	for {
		err := step()
		if err == nil || ctx.Err() != nil {
			return
		}
		slog.Error("no certificate yet", "error", err, "next try in", pause.String())
		select {
		case <-ctx.Done():
			return
		case <-time.After(pause):
		}
	}
}

// proxy passes requests for the domain to the server. It replaces any client address that the
// client itself claims, because the server trusts this header for its sign-in limit.
func proxy(c config) http.Handler {
	pass := &httputil.ReverseProxy{
		Rewrite: func(r *httputil.ProxyRequest) {
			r.SetURL(c.upstream)
			r.Out.Host = r.In.Host
			r.SetXForwarded()
		},
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, err error) {
			slog.Error("DeuxMots server", "error", err)
			http.Error(w, "DeuxMots is restarting. Try again in a moment.", http.StatusBadGateway)
		},
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !sameHost(r.Host, c.domain) {
			http.Error(w, "Unknown site", http.StatusMisdirectedRequest)
			return
		}
		w.Header().Set("Strict-Transport-Security", "max-age=31536000")
		pass.ServeHTTP(w, r)
	})
}

// redirect sends plain HTTP visitors to the HTTPS address.
func redirect(c config) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !sameHost(r.Host, c.domain) || r.Method != http.MethodGet && r.Method != http.MethodHead {
			http.Error(w, "Use https://"+c.domain, http.StatusBadRequest)
			return
		}
		http.Redirect(w, r, "https://"+c.domain+r.URL.RequestURI(), http.StatusPermanentRedirect)
	})
}

func sameHost(host, domain string) bool {
	if name, _, err := net.SplitHostPort(host); err == nil {
		host = name
	}
	return strings.EqualFold(host, domain)
}

func main() {
	check := flag.Bool("check", false, "check the settings and exit")
	flag.Parse()
	if err := run(*check); err != nil {
		fmt.Fprintln(os.Stderr, "DeuxMots proxy:", err)
		os.Exit(1)
	}
}

func run(check bool) error {
	c, err := readConfig(os.Getenv)
	if err != nil || check {
		return err
	}
	if c.storage == "" {
		return errors.New("STATE_DIRECTORY is not set; start the proxy through systemd")
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	secure, err := net.Listen("tcp", ":443")
	if err != nil {
		return err
	}
	plain, err := net.Listen("tcp", ":80")
	if err != nil {
		return err
	}
	settings, err := certificates(ctx, c)
	if err != nil {
		return err
	}
	servers := []*http.Server{newServer(proxy(c)), newServer(redirect(c))}
	servers[0].TLSConfig = settings
	failed := make(chan error, 2)
	go func() { failed <- servers[0].ServeTLS(secure, "", "") }()
	go func() { failed <- servers[1].Serve(plain) }()
	slog.Info("the proxy is ready", "address", "https://"+c.domain, "certificates", c.authority)
	select {
	case err := <-failed:
		return err
	case <-ctx.Done():
	}
	limit, done := context.WithTimeout(context.Background(), 10*time.Second)
	defer done()
	return errors.Join(servers[0].Shutdown(limit), servers[1].Shutdown(limit))
}

func newServer(handler http.Handler) *http.Server {
	return &http.Server{Handler: handler, ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 15 * time.Second,
		WriteTimeout: 75 * time.Second, IdleTimeout: 2 * time.Minute, MaxHeaderBytes: 64 << 10}
}
