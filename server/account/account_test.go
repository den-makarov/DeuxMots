package account

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/cookiejar"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/den-makarov/DeuxMots/server/fakegoogle"
)

var (
	ctx   = context.Background()
	alice = fakegoogle.Person{Subject: "1", Email: "Alice@example.org", Name: "Alice <b>", Verified: true}
)

type site struct {
	t        *testing.T
	store    *Store
	path     string
	provider *fakegoogle.Provider
	url      string
	clock    time.Time
}

func newSite(t *testing.T, people ...fakegoogle.Person) *site {
	t.Helper()
	s := &site{t: t, path: filepath.Join(t.TempDir(), "private", "users.sqlite"), clock: time.Now()}
	var err error
	if s.store, err = Open(s.path); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { s.store.Close() })
	s.store.now = func() time.Time { return s.clock }
	if s.provider, err = fakegoogle.New("", people...); err != nil {
		t.Fatal(err)
	}
	google := httptest.NewServer(s.provider)
	t.Cleanup(google.Close)
	s.provider.Issuer = google.URL
	var handler http.Handler
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { handler.ServeHTTP(w, r) }))
	t.Cleanup(server.Close)
	practice := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { io.WriteString(w, "practice") })
	handler, err = NewHandler(s.store, Config{BaseURL: server.URL, ClientID: "client", ClientSecret: "secret", Issuer: google.URL,
		KnownGroup: func(id string) bool { return id == "en-known" }}, practice)
	if err != nil {
		t.Fatal(err)
	}
	s.url = server.URL
	return s
}

func (s *site) must(err error) {
	s.t.Helper()
	if err != nil {
		s.t.Fatal(err)
	}
}

// browser is one device with its own cookies.
type browser struct {
	*site
	client *http.Client
}

func (s *site) browser() *browser {
	jar, _ := cookiejar.New(nil)
	return &browser{s, &http.Client{Jar: jar}}
}

func (b *browser) do(r *http.Request, err error) (int, string) {
	b.t.Helper()
	b.must(err)
	response, err := b.client.Do(r)
	b.must(err)
	defer response.Body.Close()
	body, err := io.ReadAll(response.Body)
	b.must(err)
	return response.StatusCode, string(body)
}

func (b *browser) get(path string) (int, string) {
	b.t.Helper()
	return b.do(http.NewRequest("GET", b.url+path, nil))
}

func (b *browser) post(path, origin string) (int, string) {
	b.t.Helper()
	r, err := http.NewRequest("POST", b.url+path, nil)
	b.must(err)
	r.Header.Set("Origin", origin)
	return b.do(r, nil)
}

// signIn opens the provider and chooses a person there.
func (b *browser) signIn(person fakegoogle.Person) (int, string) {
	b.t.Helper()
	b.client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	response, err := b.client.Get(b.url + "/auth/google/start")
	b.must(err)
	response.Body.Close()
	b.client.CheckRedirect = nil
	return b.do(http.NewRequest("GET", response.Header.Get("Location")+"&person="+person.Subject, nil))
}

func (b *browser) signedIn() bool {
	b.t.Helper()
	status, body := b.get("/api/v1/me")
	if status != http.StatusOK {
		b.t.Fatalf("me returned %d %s", status, body)
	}
	return strings.Contains(body, `"signedIn":true`)
}

func (s *site) users() (n int) {
	s.t.Helper()
	s.must(s.store.db.QueryRow("SELECT COUNT(*) FROM users").Scan(&n))
	return n
}

func TestInvitedPersonSignsInAndOut(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, " ALICE@example.org "))
	phone, laptop := s.browser(), s.browser()
	if status, body := phone.signIn(alice); status != 200 || body != "practice" {
		t.Fatalf("sign-in returned %d %s", status, body)
	}
	if _, body := phone.get("/account"); !strings.Contains(body, "Alice &lt;b&gt;") {
		t.Errorf("account page returned %s", body)
	}
	laptop.signIn(alice)
	if !phone.signedIn() || !laptop.signedIn() || s.users() != 1 {
		t.Fatal("two devices should share one user")
	}
	if _, body := phone.get("/"); body != "practice" {
		t.Errorf("practice returned %q", body)
	}
	if status, _ := phone.post("/sign-out", "https://evil.example"); status != http.StatusForbidden || !phone.signedIn() {
		t.Error("another site could sign the user out")
	}
	phone.post("/sign-out", s.url)
	if phone.signedIn() || !laptop.signedIn() {
		t.Error("sign-out should end only this device")
	}
	phone.signIn(alice)
	phone.post("/sign-out-everywhere", s.url)
	if phone.signedIn() || laptop.signedIn() {
		t.Error("sign-out everywhere left a session")
	}
}

func TestRefusedPeopleSeeTheSameMessage(t *testing.T) {
	revoked := fakegoogle.Person{Subject: "2", Email: "revoked@example.org", Verified: true}
	unverified := fakegoogle.Person{Subject: "3", Email: "alice@example.org"}
	impostor := fakegoogle.Person{Subject: "4", Email: "alice@example.org", Verified: true}
	stranger := fakegoogle.Person{Subject: "5", Email: "stranger@example.org", Verified: true}
	s := newSite(t, alice, revoked, unverified, impostor, stranger)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	s.must(s.store.Invite(ctx, "revoked@example.org"))
	s.must(s.store.RevokeInvite(ctx, "revoked@example.org"))
	messages := map[string]bool{}
	refuse := func(name string, person fakegoogle.Person) {
		b := s.browser()
		status, body := b.signIn(person)
		if status != http.StatusForbidden || b.signedIn() {
			t.Errorf("%s: got %d", name, status)
		}
		messages[body] = true
	}
	refuse("unverified", unverified) // Before Alice activates, so only verification can stop it.
	s.browser().signIn(alice)
	refuse("same email, other Google account", impostor)
	refuse("revoked", revoked)
	refuse("stranger", stranger)
	s.must(s.store.DisableUser(ctx, "alice@example.org"))
	refuse("disabled", alice)
	if len(messages) != 1 || s.users() != 1 {
		t.Errorf("%d different messages, %d users", len(messages), s.users())
	}
}

func TestIdentityFollowsSubjectNotEmail(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	s.browser().signIn(alice)
	renamed := alice
	renamed.Email = "new@example.org"
	s.provider.People = []fakegoogle.Person{renamed}
	if b := s.browser(); func() bool { b.signIn(renamed); return !b.signedIn() }() || s.users() != 1 {
		t.Error("a changed email should keep the same user")
	}
}

func TestDisableRestoreAndDelete(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b, idle := s.browser(), s.browser() // The idle device keeps its cookie while the user is disabled.
	b.signIn(alice)
	idle.signIn(alice)
	s.must(s.store.DisableUser(ctx, "alice@example.org"))
	if b.signedIn() {
		t.Error("disabled user is still signed in")
	}
	s.must(s.store.RestoreUser(ctx, "alice@example.org"))
	if b.signedIn() || idle.signedIn() {
		t.Error("restoring must not revive old sessions")
	}
	b.signIn(alice)
	if !b.signedIn() {
		t.Error("restored user cannot sign in")
	}
	if err := s.store.DeleteUser(ctx, "alice@example.org"); !errors.Is(err, ErrNotFound) {
		t.Errorf("deletion by email returned %v", err)
	}
	var id string
	s.must(s.store.db.QueryRow("SELECT id FROM users").Scan(&id))
	s.must(s.store.DeleteUser(ctx, id))
	if b.signedIn() {
		t.Error("deleted user is still signed in")
	}
	for _, table := range []string{"users", "identities", "sessions", "invitations"} {
		var n int
		s.must(s.store.db.QueryRow("SELECT COUNT(*) FROM " + table).Scan(&n))
		if n != 0 {
			t.Errorf("%s keeps %d rows", table, n)
		}
	}
	var emails int
	s.must(s.store.db.QueryRow("SELECT COUNT(*) FROM audit_events WHERE target LIKE '%@%' OR actor LIKE '%@%'").Scan(&emails))
	if emails != 0 {
		t.Error("audit log contains email addresses")
	}
	if status, _ := s.browser().signIn(alice); status != http.StatusForbidden {
		t.Error("a deleted user returned without a new invitation")
	}
}

func TestInvalidTokensAreRejected(t *testing.T) {
	for name, change := range map[string]func(map[string]any){
		"nonce":    func(c map[string]any) { c["nonce"] = "other" },
		"no nonce": func(c map[string]any) { delete(c, "nonce") },
		"issuer":   func(c map[string]any) { c["iss"] = "https://evil.example" },
		"audience": func(c map[string]any) { c["aud"] = "another-client" },
		"expired":  func(c map[string]any) { c["exp"] = time.Now().Add(-time.Minute).Unix() },
		"subject":  func(c map[string]any) { c["sub"] = "" },
	} {
		s := newSite(t, alice)
		s.must(s.store.Invite(ctx, "alice@example.org"))
		s.provider.Change = change
		b := s.browser()
		if status, _ := b.signIn(alice); status < 400 || b.signedIn() || s.users() != 0 {
			t.Errorf("%s was accepted with %d", name, status)
		}
	}
}

func TestCallbackBelongsToOneAttempt(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b := s.browser()
	var callback string
	b.client.CheckRedirect = func(r *http.Request, _ []*http.Request) error {
		if r.URL.Path == callbackPath {
			callback = r.URL.RequestURI()
			return http.ErrUseLastResponse
		}
		return nil
	}
	start, err := b.client.Get(s.url + "/auth/google/start?")
	s.must(err)
	start.Body.Close()
	b.do(http.NewRequest("GET", start.Request.URL.String()+"&person=1", nil))
	if callback == "" {
		t.Fatal("no callback")
	}
	if status, _ := s.browser().get(callback); status != http.StatusBadRequest {
		t.Errorf("another browser finished the sign-in with %d", status)
	}
	if status, _ := b.get(strings.Replace(callback, "state=", "state=x", 1)); status != http.StatusBadRequest || b.signedIn() {
		t.Errorf("a wrong state returned %d", status)
	}
	if status, _ := b.get(callback); status != http.StatusBadRequest || b.signedIn() {
		t.Errorf("a used attempt returned %d", status)
	}
	if status, _ := b.get(callbackPath + "?error=access_denied"); status != http.StatusBadRequest {
		t.Errorf("a cancelled sign-in returned %d", status)
	}
}

func TestSessionExpiryAndRenewal(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b := s.browser()
	b.signIn(alice)
	for range 3 { // Regular use keeps the session.
		s.clock = s.clock.Add(29 * 24 * time.Hour)
		if !b.signedIn() {
			t.Fatal("an active session expired")
		}
	}
	s.clock = s.clock.Add(sessionLife)
	if b.signedIn() {
		t.Error("an unused session did not expire")
	}
}

func TestTokensAreNotStored(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b := s.browser()
	b.signIn(alice)
	address, _ := url.Parse(s.url)
	cookies := b.client.Jar.Cookies(address)
	if len(cookies) != 1 {
		t.Fatalf("expected only the session cookie, got %d", len(cookies))
	}
	for _, suffix := range []string{"", "-wal"} {
		raw, err := os.ReadFile(s.path + suffix)
		s.must(err)
		if bytes.Contains(raw, []byte(cookies[0].Value)) {
			t.Error("the database contains a usable session token")
		}
		if info, _ := os.Stat(s.path + suffix); info.Mode().Perm() != 0o600 {
			t.Errorf("database%s has mode %v", suffix, info.Mode())
		}
	}
}

func TestSecureCookiesAndConfiguration(t *testing.T) {
	s := newSite(t)
	h, err := NewHandler(s.store, Config{BaseURL: "https://words.example.org", ClientID: "c", ClientSecret: "s"}, http.NotFoundHandler())
	s.must(err)
	w := httptest.NewRecorder()
	h.setCookie(w, "session", "token", sessionLife)
	if got := w.Header().Get("Set-Cookie"); got != "__Host-deuxmots-session=token; Path=/; Max-Age=2592000; HttpOnly; Secure; SameSite=Lax" {
		t.Error(got)
	}
	for _, bad := range []Config{
		{BaseURL: "http://words.example.org", ClientID: "c", ClientSecret: "s"},
		{BaseURL: "https://words.example.org/path", ClientID: "c", ClientSecret: "s"},
		{BaseURL: "https://words.example.org", ClientID: "c", ClientSecret: "s", Issuer: "http://127.0.0.1:1"},
		{BaseURL: "https://words.example.org", ClientID: "c"},
		{},
	} {
		if _, err := NewHandler(s.store, bad, http.NotFoundHandler()); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
}

func TestAttemptLimit(t *testing.T) {
	s := newSite(t)
	h := &limiter{max: 2, window: time.Minute, now: s.store.now}
	if !h.allow("a") || !h.allow("a") || h.allow("a") || !h.allow("b") {
		t.Error("limit is not applied per client")
	}
	s.clock = s.clock.Add(time.Minute)
	if !h.allow("a") {
		t.Error("limit does not end")
	}
	r := httptest.NewRequest("GET", "/", nil)
	r.Header.Set("X-Forwarded-For", "1.1.1.1, 2.2.2.2")
	r.RemoteAddr = "127.0.0.1:5"
	if got := client(r); got != "2.2.2.2" {
		t.Errorf("behind the proxy the client is %s", got)
	}
	r.RemoteAddr = "3.3.3.3:5"
	if got := client(r); got != "3.3.3.3" {
		t.Errorf("a direct client could pretend to be %s", got)
	}
}

func TestUnreachableProviderKeepsPracticeAvailable(t *testing.T) {
	s := newSite(t)
	s.provider.Issuer = "https://wrong.example"
	b := s.browser()
	if status, _ := b.get("/auth/google/start"); status != http.StatusServiceUnavailable {
		t.Errorf("start returned %d", status)
	}
	if _, body := b.get("/"); body != "practice" {
		t.Error("practice stopped")
	}
}

func TestAdminCommandsAndReopening(t *testing.T) {
	s := newSite(t)
	run := func(args ...string) (string, error) {
		var out bytes.Buffer
		err := s.store.Admin(ctx, &out, args)
		return out.String(), err
	}
	for _, bad := range [][]string{{}, {"unknown"}, {"invite"}, {"invite", "not-an-address"}, {"invite", "Name <a@example.org>"},
		{"revoke-invite", "a@example.org"}, {"disable-user", "a@example.org"}, {"stats", "extra"}} {
		if _, err := run(bad...); err == nil {
			t.Errorf("%v was accepted", bad)
		}
	}
	for _, good := range [][]string{{"invite", "a@example.org"}, {"revoke-invite", "a@example.org"}, {"invite", "a@example.org"}} {
		if _, err := run(good...); err != nil {
			t.Errorf("%v: %v", good, err)
		}
	}
	if _, err := run("invite", "A@example.org"); err == nil {
		t.Error("a second invitation was accepted")
	}
	s.must(s.store.Close())
	var err error
	s.store, err = Open(s.path)
	s.must(err)
	if out, err := run("list-users"); err != nil || !strings.Contains(out, "a@example.org  pending") {
		t.Errorf("%q %v", out, err)
	}
	if out, _ := run("stats"); strings.Contains(out, "@") || !strings.Contains(out, "Unused invitations: 1") {
		t.Error(out)
	}
	_, err = s.store.db.Exec("PRAGMA user_version = 99")
	s.must(err)
	s.must(s.store.Close())
	if _, err := Open(s.path); err == nil {
		t.Error("opened a database from a newer version")
	}
	s.store, err = Open(filepath.Join(t.TempDir(), "x ?#%.sqlite"))
	s.must(err)
}

func TestSignInReturnsOnlyToKnownGroups(t *testing.T) {
	for given, want := range map[string]string{
		"en-known": "/?group=en-known", "en-other": "/", "": "/",
		"https://evil.example": "/", "//evil.example": "/", "en-known.x": "/", "en-known\r\nX: y": "/",
	} {
		s := newSite(t, alice)
		s.must(s.store.Invite(ctx, "alice@example.org"))
		b := s.browser()
		var last string
		b.client.CheckRedirect = func(r *http.Request, _ []*http.Request) error {
			last = r.URL.RequestURI()
			if strings.HasPrefix(last, "/auth?") && r.URL.Host != strings.TrimPrefix(s.url, "http://") {
				return http.ErrUseLastResponse
			}
			return nil
		}
		response, err := b.client.Get(s.url + "/auth/google/start?" + url.Values{"group": {given}}.Encode())
		s.must(err)
		response.Body.Close()
		b.do(http.NewRequest("GET", response.Header.Get("Location")+"&person=1", nil))
		if last != want {
			t.Errorf("%q returned to %q", given, last)
		}
	}
}

func TestOtherSitesCannotUseUpTheLimit(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	b := s.browser()
	for range 25 {
		for _, path := range []string{"/auth/google/start", callbackPath} {
			r, err := http.NewRequest("GET", s.url+path, nil)
			s.must(err)
			r.Header.Set("Sec-Fetch-Dest", "image")
			if status, _ := b.do(r, nil); status != http.StatusBadRequest {
				t.Fatalf("embedded %s returned %d", path, status)
			}
		}
		if status, _ := b.get(callbackPath + "?state=x&code=y"); status != http.StatusBadRequest {
			t.Fatalf("an answer without an attempt returned %d", status)
		}
	}
	b.client.CheckRedirect = func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }
	for range 12 {
		b.get("/auth/google/start")
		if status, _ := b.get(callbackPath + "?state=x&code=y"); status != http.StatusBadRequest {
			t.Fatalf("a wrong answer returned %d", status)
		}
	}
	if b.signIn(alice); !b.signedIn() {
		t.Error("the person cannot sign in")
	}
}

func TestLimitCoversNetworksAndMemory(t *testing.T) {
	h := &limiter{max: 2, window: time.Hour, now: time.Now}
	if !h.allow("2001:db8::1") || !h.allow("2001:db8::2") || h.allow("2001:db8::3") {
		t.Error("addresses of one IPv6 network are counted apart")
	}
	if !h.allow("2001:db8:0:1::1") || !h.allow("::ffff:192.0.2.1") || !h.allow("::ffff:192.0.2.2") || !h.allow("::ffff:192.0.2.3") {
		t.Error("different networks are counted together")
	}
	for i := range limiterSize + 10 {
		h.allow(fmt.Sprint("client-", i))
	}
	if len(h.count) > limiterSize {
		t.Errorf("%d clients in memory", len(h.count))
	}
}

func TestWaitingForTheProviderIsShared(t *testing.T) {
	release, requests := make(chan struct{}), atomic.Int32{}
	silent := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		<-release
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer silent.Close()
	g := newGoogle(Config{Issuer: silent.URL}, &url.URL{Scheme: "http", Host: "localhost"})
	short, cancel := context.WithTimeout(ctx, 20*time.Millisecond)
	defer cancel()
	if _, _, err := g.connect(short); !errors.Is(err, context.DeadlineExceeded) {
		t.Errorf("a visitor who left still waits: %v", err)
	}
	results := make(chan error, 5)
	for range cap(results) {
		go func() { _, _, err := g.connect(ctx); results <- err }()
	}
	close(release)
	for range cap(results) {
		if err := <-results; err == nil {
			t.Error("connected to a broken provider")
		}
	}
	if n := requests.Load(); n != 1 {
		t.Errorf("%d requests to the provider", n)
	}
	g.mu.Lock()
	g.attempt.ended = time.Now().Add(-retryAfter)
	g.mu.Unlock()
	g.connect(ctx)
	if n := requests.Load(); n != 2 {
		t.Errorf("no new try after the pause: %d requests", n)
	}
}

func TestDeletedAddressLeavesTheFiles(t *testing.T) {
	s := newSite(t, alice)
	s.must(s.store.Invite(ctx, "alice@example.org"))
	s.browser().signIn(alice)
	other, err := Open(s.path) // The administrator's command runs beside the server.
	s.must(err)
	defer other.Close()
	var id string
	s.must(other.db.QueryRow("SELECT id FROM users").Scan(&id))
	s.must(other.DeleteUser(ctx, id))
	for _, suffix := range []string{"", "-wal"} {
		raw, err := os.ReadFile(s.path + suffix)
		s.must(err)
		if bytes.Contains(raw, []byte("alice@example.org")) {
			t.Errorf("the address is still in users.sqlite%s", suffix)
		}
	}
}

func TestLookalikeAddressIsRefused(t *testing.T) {
	kate := fakegoogle.Person{Subject: "k", Email: "\u212aate@example.org", Verified: true, Name: "K"}
	s := newSite(t, kate)
	s.must(s.store.Invite(ctx, "kate@example.org"))
	if status, _ := s.browser().signIn(kate); status != http.StatusForbidden {
		t.Errorf("a different address used the invitation: %d", status)
	}
}
