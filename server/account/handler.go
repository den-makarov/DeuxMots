package account

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"html/template"
	"log/slog"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"regexp"
	"strings"
	"sync"
	"time"
)

//go:embed page.html
var pageSource string

var page = template.Must(template.New("page").Parse(pageSource))

var groupID = regexp.MustCompile(`^[a-z0-9-]{1,80}$`)

const attemptLife = 10 * time.Minute

// Handler adds sign-in, sign-out and the account page to the practice app.
type Handler struct {
	store  *Store
	google *google
	secure bool
	limit  *limiter
	known  func(string) bool
	routes http.Handler
}

// NewHandler serves account routes and passes everything else to next.
func NewHandler(store *Store, config Config, next http.Handler) (*Handler, error) {
	base, err := config.validate()
	if err != nil {
		return nil, err
	}
	h := &Handler{store: store, known: config.KnownGroup, google: newGoogle(config, base), secure: base.Scheme == "https",
		limit: &limiter{max: 20, window: 10 * time.Minute, now: store.now}}
	mux := http.NewServeMux()
	mux.HandleFunc("GET /account", h.account)
	mux.HandleFunc("GET /auth/google/start", h.start)
	mux.HandleFunc("GET "+callbackPath, h.callback)
	mux.HandleFunc("POST /sign-out", h.signOut)
	mux.HandleFunc("POST /sign-out-everywhere", h.signOutEverywhere)
	mux.HandleFunc("GET /api/v1/me", h.me)
	mux.Handle("/", next)
	h.routes = http.NewCrossOriginProtection().Handler(mux)
	return h, nil
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) { h.routes.ServeHTTP(w, r) }

// User returns the signed-in user, or nil for a guest.
func (h *Handler) User(w http.ResponseWriter, r *http.Request) (*User, error) {
	cookie, err := r.Cookie(h.name("session"))
	if err != nil {
		return nil, nil
	}
	user, renewed, err := h.store.Session(r.Context(), cookie.Value)
	if errors.Is(err, ErrNotFound) {
		h.setCookie(w, "session", "", -1)
		return nil, nil
	}
	if renewed {
		h.setCookie(w, "session", cookie.Value, sessionLife)
	}
	return user, err
}

func (h *Handler) start(w http.ResponseWriter, r *http.Request) {
	if embedded(r) {
		h.message(w, http.StatusBadRequest, "Open this page directly to sign in.")
		return
	}
	if !h.limit.allow(client(r)) {
		h.message(w, http.StatusTooManyRequests, "Too many sign-in attempts. Wait a few minutes and try again.")
		return
	}
	attempt := newAttempt(h.group(r.URL.Query().Get("group")))
	target, err := h.google.start(r.Context(), attempt)
	if err != nil {
		slog.Error("sign-in provider", "error", err)
		h.message(w, http.StatusServiceUnavailable, "Google sign-in is temporarily unavailable. Try again later.")
		return
	}
	h.setCookie(w, "attempt", attempt.encode(), attemptLife)
	w.Header().Set("Cache-Control", "no-store")
	http.Redirect(w, r, target, http.StatusSeeOther)
}

func (h *Handler) callback(w http.ResponseWriter, r *http.Request) {
	if embedded(r) {
		h.message(w, http.StatusBadRequest, "Open this page directly to sign in.")
		return
	}
	cookie, err := r.Cookie(h.name("attempt"))
	h.setCookie(w, "attempt", "", -1) // Each attempt works once.
	attempt, ok := attempt{}, false
	if err == nil {
		attempt, ok = decodeAttempt(cookie.Value)
	}
	if !ok || r.URL.Query().Get("error") != "" || !same(r.URL.Query().Get("state"), attempt.state) {
		h.message(w, http.StatusBadRequest, "Sign-in was not completed. Please try again.")
		return
	}
	// Only answers to an attempt from this browser count, so other sites cannot use up the limit.
	if !h.limit.allow(client(r)) {
		h.message(w, http.StatusTooManyRequests, "Too many sign-in attempts. Wait a few minutes and try again.")
		return
	}
	who, err := h.google.finish(r.Context(), attempt, r.URL.Query())
	if err != nil {
		slog.Warn("sign-in rejected", "error", err)
		h.message(w, http.StatusBadRequest, "Sign-in was not completed. Please try again.")
		return
	}
	token, err := h.store.SignIn(r.Context(), who)
	if errors.Is(err, ErrDenied) {
		// One message for uninvited, revoked and disabled people.
		h.message(w, http.StatusForbidden, "This Google account does not have access. Ask the person who runs this site for an invitation.")
		return
	} else if err != nil {
		h.broken(w, err)
		return
	}
	if old, err := r.Cookie(h.name("session")); err == nil {
		if err := h.store.SignOut(r.Context(), old.Value); err != nil {
			slog.Error("end previous session", "error", err)
		}
	}
	h.setCookie(w, "session", token, sessionLife)
	w.Header().Set("Cache-Control", "no-store")
	target := "/"
	// The cookie could have been edited, so check the group again.
	if group := h.group(attempt.group); group != "" {
		target += "?" + url.Values{"group": {group}}.Encode()
	}
	http.Redirect(w, r, target, http.StatusSeeOther)
}

// group returns the ID if it names an existing group and fits in a cookie.
func (h *Handler) group(id string) string {
	if h.known == nil || !groupID.MatchString(id) || !h.known(id) {
		return ""
	}
	return id
}

func (h *Handler) signOut(w http.ResponseWriter, r *http.Request) {
	if cookie, err := r.Cookie(h.name("session")); err == nil {
		if err := h.store.SignOut(r.Context(), cookie.Value); err != nil {
			h.broken(w, err)
			return
		}
	}
	h.signedOut(w, r)
}

func (h *Handler) signOutEverywhere(w http.ResponseWriter, r *http.Request) {
	user, err := h.User(w, r)
	if err == nil && user != nil {
		err = h.store.SignOutEverywhere(r.Context(), user.ID)
	}
	if err != nil {
		h.broken(w, err)
		return
	}
	h.signedOut(w, r)
}

func (h *Handler) signedOut(w http.ResponseWriter, r *http.Request) {
	h.setCookie(w, "session", "", -1)
	w.Header().Set("Cache-Control", "no-store")
	http.Redirect(w, r, "/account", http.StatusSeeOther)
}

func (h *Handler) account(w http.ResponseWriter, r *http.Request) {
	user, err := h.User(w, r)
	if err != nil {
		h.broken(w, err)
		return
	}
	h.render(w, http.StatusOK, view{User: user})
}

func (h *Handler) me(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	user, err := h.User(w, r)
	body := map[string]any{"signedIn": user != nil}
	if err != nil {
		slog.Error("account", "error", err)
		w.WriteHeader(http.StatusInternalServerError)
		body = map[string]any{"error": map[string]string{"code": "account_unavailable", "message": "Account unavailable"}}
	} else if user != nil {
		body["displayName"], body["email"] = user.Name, user.Email
	}
	json.NewEncoder(w).Encode(body)
}

type view struct {
	User    *User
	Message string
}

func (h *Handler) message(w http.ResponseWriter, status int, text string) {
	h.render(w, status, view{Message: text})
}

func (h *Handler) broken(w http.ResponseWriter, err error) {
	slog.Error("account", "error", err)
	h.message(w, http.StatusInternalServerError, "Something went wrong. Please try again.")
}

func (h *Handler) render(w http.ResponseWriter, status int, data view) {
	var buffer bytes.Buffer
	if err := page.Execute(&buffer, data); err != nil {
		slog.Error("account page", "error", err)
		http.Error(w, "Internal error", http.StatusInternalServerError)
		return
	}
	header := w.Header()
	header.Set("Content-Type", "text/html; charset=utf-8")
	header.Set("Cache-Control", "no-store")
	header.Set("X-Content-Type-Options", "nosniff")
	header.Set("Referrer-Policy", "no-referrer")
	// The sign-in form is redirected to the provider, so browsers require its address here.
	header.Set("Content-Security-Policy", "default-src 'none'; style-src 'self'; img-src 'self'; form-action 'self' "+h.google.issuer+"; base-uri 'none'; frame-ancestors 'none'")
	w.WriteHeader(status)
	w.Write(buffer.Bytes())
}

// name adds the browser-enforced prefix that ties a cookie to this exact HTTPS site.
func (h *Handler) name(short string) string {
	if h.secure {
		return "__Host-deuxmots-" + short
	}
	return "deuxmots-" + short
}

func (h *Handler) setCookie(w http.ResponseWriter, short, value string, life time.Duration) {
	seconds := int(life / time.Second)
	if life < 0 {
		seconds = -1
	}
	http.SetCookie(w, &http.Cookie{Name: h.name(short), Value: value, Path: "/", MaxAge: seconds,
		HttpOnly: true, Secure: h.secure, SameSite: http.SameSiteLaxMode})
}

// embedded reports whether another page loads this address, for example as an image.
func embedded(r *http.Request) bool {
	kind := r.Header.Get("Sec-Fetch-Dest")
	return kind != "" && kind != "document"
}

// client returns the caller's address. Only a proxy on this computer may state it for someone else.
func client(r *http.Request) string {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return r.RemoteAddr
	}
	if forwarded := r.Header.Values("X-Forwarded-For"); isLocal(host) && len(forwarded) > 0 {
		all := strings.Split(strings.Join(forwarded, ","), ",")
		return strings.TrimSpace(all[len(all)-1])
	}
	return host
}

// limiter allows a fixed number of attempts per client and time window.
type limiter struct {
	max    int
	window time.Duration
	now    func() time.Time

	mu    sync.Mutex
	since time.Time
	count map[string]int
}

// limiterSize bounds the memory for one window. Starting again when it is full keeps sign-in
// available; Google still checks every sign-in.
const limiterSize = 10000

func (l *limiter) allow(address string) bool {
	key := address
	// One IPv6 customer usually has a whole /64 network.
	if ip, err := netip.ParseAddr(address); err == nil && ip.Unmap().Is6() {
		network, _ := ip.WithZone("").Prefix(64)
		key = network.String()
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	if _, seen := l.count[key]; l.count == nil || now.Sub(l.since) >= l.window || !seen && len(l.count) >= limiterSize {
		l.since, l.count = now, map[string]int{}
	}
	l.count[key]++
	return l.count[key] <= l.max
}
