package account

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"errors"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"github.com/coreos/go-oidc/v3/oidc"
	"golang.org/x/oauth2"
)

const (
	googleIssuer = "https://accounts.google.com"
	callbackPath = "/auth/google/callback"
)

// Config describes the public address of the site and its Google client.
type Config struct {
	BaseURL, ClientID, ClientSecret string
	// Issuer replaces Google with a local test provider. It works only for a site on this computer.
	Issuer string
	// KnownGroup accepts a group to open after sign-in. Nothing else is accepted as a return address.
	KnownGroup func(id string) bool
}

func (c Config) validate() (*url.URL, error) {
	base, err := url.Parse(c.BaseURL)
	if err != nil || base.Host == "" || strings.Trim(base.Path, "/") != "" || base.RawQuery != "" || base.User != nil {
		return nil, errors.New("the base URL must look like https://words.example.org")
	}
	local := isLocal(base.Hostname())
	if base.Scheme != "https" && !(base.Scheme == "http" && local) {
		return nil, errors.New("the base URL must use https, except on localhost")
	}
	if c.Issuer != "" && !local {
		return nil, errors.New("a test sign-in provider is allowed only on localhost")
	}
	if c.ClientID == "" || c.ClientSecret == "" {
		return nil, errors.New("the Google client ID and secret are required")
	}
	return &url.URL{Scheme: base.Scheme, Host: base.Host}, nil
}

func isLocal(host string) bool {
	ip := net.ParseIP(host)
	return host == "localhost" || ip != nil && ip.IsLoopback()
}

// google runs the authorization code flow. The provider is contacted on first use, so the practice
// app also starts when Google is unreachable.
type google struct {
	issuer string
	config oauth2.Config
	client *http.Client

	mu       sync.Mutex
	provider *oidc.Provider
	attempt  *discovery
}

// discovery is one request for the provider's settings, shared by everyone who waits for it.
type discovery struct {
	done  chan struct{}
	ended time.Time
	err   error
}

// retryAfter keeps an unreachable provider from delaying every sign-in again.
const retryAfter = 5 * time.Second

func newGoogle(c Config, base *url.URL) *google {
	issuer := c.Issuer
	if issuer == "" {
		issuer = googleIssuer
	}
	return &google{issuer: issuer, client: &http.Client{Timeout: 10 * time.Second},
		config: oauth2.Config{ClientID: c.ClientID, ClientSecret: c.ClientSecret,
			RedirectURL: base.JoinPath(callbackPath).String(), Scopes: []string{oidc.ScopeOpenID, "email", "profile"}}}
}

func (g *google) connect(ctx context.Context) (*oidc.Provider, oauth2.Config, error) {
	g.mu.Lock()
	if g.provider == nil && (g.attempt == nil || !g.attempt.ended.IsZero() && time.Since(g.attempt.ended) >= retryAfter) {
		g.attempt = &discovery{done: make(chan struct{})}
		go g.discover(g.attempt)
	}
	provider, current := g.provider, g.attempt
	g.mu.Unlock()
	if provider == nil {
		select {
		case <-ctx.Done():
			return nil, oauth2.Config{}, ctx.Err()
		case <-current.done:
		}
		if current.err != nil {
			return nil, oauth2.Config{}, current.err
		}
		g.mu.Lock()
		provider = g.provider
		g.mu.Unlock()
	}
	config := g.config
	config.Endpoint = provider.Endpoint()
	return provider, config, nil
}

func (g *google) discover(current *discovery) {
	// The provider keeps this context for later key downloads, so it must not end with a request.
	provider, err := oidc.NewProvider(oidc.ClientContext(context.Background(), g.client), g.issuer)
	g.mu.Lock()
	defer g.mu.Unlock()
	if err == nil {
		g.provider = provider
	}
	current.err, current.ended = err, time.Now()
	close(current.done)
}

// attempt ties one sign-in to the browser that started it.
type attempt struct{ state, nonce, verifier, group string }

func newAttempt(group string) attempt {
	return attempt{group: group, state: rand.Text(), nonce: rand.Text(), verifier: oauth2.GenerateVerifier()}
}

func (a attempt) encode() string {
	return strings.Join([]string{a.state, a.nonce, a.verifier, a.group}, ".")
}

func decodeAttempt(raw string) (attempt, bool) {
	parts := strings.Split(raw, ".")
	if len(parts) != 4 || parts[0] == "" || parts[1] == "" || parts[2] == "" {
		return attempt{}, false
	}
	return attempt{parts[0], parts[1], parts[2], parts[3]}, true
}

func (g *google) start(ctx context.Context, a attempt) (string, error) {
	_, config, err := g.connect(ctx)
	if err != nil {
		return "", err
	}
	return config.AuthCodeURL(a.state, oidc.Nonce(a.nonce), oauth2.S256ChallengeOption(a.verifier),
		oauth2.SetAuthURLParam("prompt", "select_account")), nil
}

// finish exchanges the code and checks the signature, issuer, audience, expiry and nonce.
func (g *google) finish(ctx context.Context, a attempt, query url.Values) (Identity, error) {
	if !same(query.Get("state"), a.state) {
		return Identity{}, errors.New("state does not match")
	}
	provider, config, err := g.connect(ctx)
	if err != nil {
		return Identity{}, err
	}
	ctx = oidc.ClientContext(ctx, g.client)
	token, err := config.Exchange(ctx, query.Get("code"), oauth2.VerifierOption(a.verifier))
	if err != nil {
		return Identity{}, err
	}
	raw, ok := token.Extra("id_token").(string)
	if !ok {
		return Identity{}, errors.New("no identity token")
	}
	verified, err := provider.Verifier(&oidc.Config{ClientID: config.ClientID}).Verify(ctx, raw)
	if err != nil {
		return Identity{}, err
	}
	if !same(verified.Nonce, a.nonce) {
		return Identity{}, errors.New("nonce does not match")
	}
	var claims struct {
		Email         string `json:"email"`
		EmailVerified bool   `json:"email_verified"`
		Name          string `json:"name"`
	}
	if err := verified.Claims(&claims); err != nil {
		return Identity{}, err
	}
	return Identity{Provider: "google", Subject: verified.Subject, Email: claims.Email,
		EmailVerified: claims.EmailVerified, Name: claims.Name}, nil
}

func same(a, b string) bool { return a != "" && subtle.ConstantTimeCompare([]byte(a), []byte(b)) == 1 }
