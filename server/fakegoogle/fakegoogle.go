// Package fakegoogle imitates Google sign-in for tests and local development. It accepts anyone and
// must never be used for a real site.
package fakegoogle

import (
	"crypto"
	"crypto/rand"
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"html/template"
	"math/big"
	"net/http"
	"net/url"
	"sync"
	"time"
)

// Person is a made-up Google account.
type Person struct {
	Subject, Email, Name string
	Verified             bool
	Expect               string // Shown on the page, to tell people what should happen.
}

type grant struct {
	person                                 Person
	client, redirect, nonce, codeChallenge string
}

// Provider is an OpenID Connect provider with one signing key.
type Provider struct {
	Issuer string
	People []Person
	// Change may alter token claims before signing, to test rejection.
	Change func(claims map[string]any)

	key    *rsa.PrivateKey
	mu     sync.Mutex
	grants map[string]grant
}

func New(issuer string, people ...Person) (*Provider, error) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		return nil, err
	}
	return &Provider{Issuer: issuer, People: people, key: key, grants: map[string]grant{}}, nil
}

var choose = template.Must(template.New("").Parse(`<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><title>Fake Google</title><h1>Fake Google sign-in</h1>
<p>For local testing only. Choose a made-up account.</p><ul>
{{range .}}<li><a href="{{.Link}}">{{.Name}} ({{.Email}}{{if not .Verified}}, unverified{{end}})</a>{{with .Expect}} — {{.}}{{end}}</li>{{end}}</ul></html>`))

func (p *Provider) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	switch r.URL.Path {
	case "/.well-known/openid-configuration":
		reply(w, map[string]any{"issuer": p.Issuer, "authorization_endpoint": p.Issuer + "/auth",
			"token_endpoint": p.Issuer + "/token", "jwks_uri": p.Issuer + "/keys",
			"id_token_signing_alg_values_supported": []string{"RS256"}})
	case "/keys":
		reply(w, map[string]any{"keys": []any{map[string]string{"kty": "RSA", "alg": "RS256", "use": "sig", "kid": "fake",
			"n": encode(p.key.N.Bytes()), "e": encode(big.NewInt(int64(p.key.E)).Bytes())}}})
	case "/auth":
		p.authorize(w, r)
	case "/token":
		p.token(w, r)
	default:
		http.NotFound(w, r)
	}
}

func (p *Provider) authorize(w http.ResponseWriter, r *http.Request) {
	query := r.URL.Query()
	for _, person := range p.People {
		if person.Subject != query.Get("person") {
			continue
		}
		code := rand.Text()
		p.mu.Lock()
		p.grants[code] = grant{person, query.Get("client_id"), query.Get("redirect_uri"), query.Get("nonce"), query.Get("code_challenge")}
		p.mu.Unlock()
		http.Redirect(w, r, query.Get("redirect_uri")+"?"+url.Values{"code": {code}, "state": {query.Get("state")}}.Encode(), http.StatusSeeOther)
		return
	}
	type option struct {
		Person
		Link string
	}
	var options []option
	for _, person := range p.People {
		query.Set("person", person.Subject)
		options = append(options, option{person, "/auth?" + query.Encode()})
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	choose.Execute(w, options)
}

func (p *Provider) token(w http.ResponseWriter, r *http.Request) {
	code := r.PostFormValue("code")
	p.mu.Lock()
	given, ok := p.grants[code]
	delete(p.grants, code)
	p.mu.Unlock()
	challenge := sha256.Sum256([]byte(r.PostFormValue("code_verifier")))
	if !ok || given.redirect != r.PostFormValue("redirect_uri") || given.codeChallenge != encode(challenge[:]) {
		http.Error(w, `{"error":"invalid_grant"}`, http.StatusBadRequest)
		return
	}
	now := time.Now()
	claims := map[string]any{"iss": p.Issuer, "aud": given.client, "sub": given.person.Subject, "nonce": given.nonce,
		"iat": now.Unix(), "exp": now.Add(time.Hour).Unix(), "email": given.person.Email,
		"email_verified": given.person.Verified, "name": given.person.Name}
	if p.Change != nil {
		p.Change(claims)
	}
	signed, err := p.sign(claims)
	if err != nil {
		http.Error(w, err.Error(), http.StatusInternalServerError)
		return
	}
	reply(w, map[string]any{"access_token": rand.Text(), "token_type": "Bearer", "expires_in": 3600, "id_token": signed})
}

func (p *Provider) sign(claims map[string]any) (string, error) {
	body, err := json.Marshal(claims)
	if err != nil {
		return "", err
	}
	text := encode([]byte(`{"alg":"RS256","typ":"JWT","kid":"fake"}`)) + "." + encode(body)
	sum := sha256.Sum256([]byte(text))
	signature, err := rsa.SignPKCS1v15(rand.Reader, p.key, crypto.SHA256, sum[:])
	return text + "." + encode(signature), err
}

func encode(raw []byte) string { return base64.RawURLEncoding.EncodeToString(raw) }

func reply(w http.ResponseWriter, body any) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(body)
}
