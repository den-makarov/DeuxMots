package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/letsencrypt/pebble/v2/ca"
	"github.com/letsencrypt/pebble/v2/db"
	"github.com/letsencrypt/pebble/v2/va"
	"github.com/letsencrypt/pebble/v2/wfe"
	"github.com/miekg/dns"
)

const (
	domain = "words.example.org"
	zone   = "Z123TEST"
)

// fakeAWS stores DNS records like Route 53 and answers DNS queries for them. It allows only the
// requests that the policy in docs/https-setup.md allows.
type fakeAWS struct {
	t       *testing.T
	mu      sync.Mutex
	records map[string]string
	refused []string
	changes int
}

func (f *fakeAWS) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	f.mu.Lock()
	defer f.mu.Unlock()
	const info = `<ChangeInfo><Id>/change/C1</Id><Status>INSYNC</Status><SubmittedAt>2026-01-01T00:00:00Z</SubmittedAt></ChangeInfo>`
	const space = ` xmlns="https://route53.amazonaws.com/doc/2013-04-01/"`
	records := "/2013-04-01/hostedzone/" + zone + "/rrset"
	path := strings.TrimSuffix(r.URL.Path, "/")
	switch {
	case r.Method == "GET" && path == records:
		var sets strings.Builder
		for name, value := range f.records {
			fmt.Fprintf(&sets, "<ResourceRecordSet><Name>%s</Name><Type>TXT</Type><TTL>60</TTL><ResourceRecords><ResourceRecord><Value>%s</Value></ResourceRecord></ResourceRecords></ResourceRecordSet>", name, value)
		}
		fmt.Fprintf(w, "<ListResourceRecordSetsResponse%s><ResourceRecordSets>%s</ResourceRecordSets><IsTruncated>false</IsTruncated><MaxItems>100</MaxItems></ListResourceRecordSetsResponse>", space, sets.String())
	case r.Method == "POST" && path == records:
		var body struct {
			Changes []struct {
				Action string
				Name   string `xml:"ResourceRecordSet>Name"`
				Type   string `xml:"ResourceRecordSet>Type"`
				Value  string `xml:"ResourceRecordSet>ResourceRecords>ResourceRecord>Value"`
			} `xml:"ChangeBatch>Changes>Change"`
		}
		if err := xml.NewDecoder(r.Body).Decode(&body); err != nil {
			f.t.Error(err)
		}
		for _, change := range body.Changes {
			if change.Type != "TXT" || strings.TrimSuffix(change.Name, ".") != "_acme-challenge."+domain {
				f.refused = append(f.refused, change.Action+" "+change.Type+" "+change.Name)
				w.WriteHeader(http.StatusForbidden)
				return
			}
			f.changes++
			name := strings.TrimSuffix(change.Name, ".") + "."
			if change.Action == "DELETE" {
				delete(f.records, name)
			} else {
				f.records[name] = change.Value
			}
		}
		fmt.Fprintf(w, "<ChangeResourceRecordSetsResponse%s>%s</ChangeResourceRecordSetsResponse>", space, info)
	default:
		f.refused = append(f.refused, r.Method+" "+path)
		w.WriteHeader(http.StatusForbidden)
	}
}

func (f *fakeAWS) ServeDNS(w dns.ResponseWriter, q *dns.Msg) {
	f.mu.Lock()
	defer f.mu.Unlock()
	answer := new(dns.Msg)
	answer.SetReply(q)
	name := strings.ToLower(q.Question[0].Name)
	switch value := f.records[name]; {
	case q.Question[0].Qtype == dns.TypeTXT && value != "":
		answer.Answer = append(answer.Answer, &dns.TXT{Hdr: dns.RR_Header{Name: name, Rrtype: dns.TypeTXT, Class: dns.ClassINET, Ttl: 1},
			Txt: []string{strings.Trim(value, `"`)}})
	case q.Question[0].Qtype == dns.TypeSOA && name == "example.org.":
		answer.Answer = append(answer.Answer, &dns.SOA{Hdr: dns.RR_Header{Name: name, Rrtype: dns.TypeSOA, Class: dns.ClassINET, Ttl: 1},
			Ns: "ns.example.org.", Mbox: "admin.example.org."})
	}
	w.WriteMsg(answer)
}

// TestCertificateThroughDNS gets a certificate from Pebble, the test server of Let's Encrypt.
func TestCertificateThroughDNS(t *testing.T) {
	t.Setenv("PEBBLE_VA_NOSLEEP", "1")
	t.Setenv("PEBBLE_WFE_NONCEREJECT", "0")
	aws := &fakeAWS{t: t, records: map[string]string{}}
	api := httptest.NewServer(aws)
	defer api.Close()
	t.Setenv("AWS_ENDPOINT_URL_ROUTE_53", api.URL)
	t.Setenv("AWS_REGION", "us-east-1")
	t.Setenv("AWS_ACCESS_KEY_ID", "test")
	t.Setenv("AWS_SECRET_ACCESS_KEY", "test")

	packets, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	stream, err := net.Listen("tcp", packets.LocalAddr().String())
	if err != nil {
		t.Fatal(err)
	}
	for _, server := range []*dns.Server{{PacketConn: packets, Handler: aws}, {Listener: stream, Handler: aws}} {
		go server.ActivateAndServe()
		defer server.Shutdown()
	}

	quiet, memory := log.New(io.Discard, "", 0), db.NewMemoryStore()
	authority := ca.New(quiet, memory, "", "ecdsa", 0, 1, map[string]ca.Profile{"default": {ValidityPeriod: 7776000}})
	front := wfe.New(quiet, memory, va.New(quiet, 0, 0, false, packets.LocalAddr().String(), memory), authority, []string{"test"}, false, false, 1, 1)
	acme := httptest.NewTLSServer(front.Handler())
	defer acme.Close()
	trusted := x509.NewCertPool()
	trusted.AddCert(acme.Certificate())

	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, r.Host, " ", r.Header.Get("X-Forwarded-For"))
	}))
	defer app.Close()
	upstream, _ := url.Parse(app.URL)
	c := config{domain: domain, zone: zone, authority: acme.URL + wfe.DirectoryPath, storage: t.TempDir(), upstream: upstream,
		resolvers: []string{packets.LocalAddr().String()}, roots: trusted}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	settings, err := certificates(ctx, c)
	if err != nil {
		t.Fatal(err)
	}
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	server := newServer(proxy(c))
	server.TLSConfig = settings
	go server.ServeTLS(listener, "", "")
	defer server.Close()

	issued := x509.NewCertPool()
	issued.AddCert(authority.GetRootCert(0).Cert)
	client := &http.Client{Transport: &http.Transport{ForceAttemptHTTP2: true, TLSClientConfig: &tls.Config{RootCAs: issued},
		DialContext: func(ctx context.Context, network, _ string) (net.Conn, error) {
			return new(net.Dialer).DialContext(ctx, network, listener.Addr().String())
		}}}
	request, _ := http.NewRequest("GET", "https://"+domain+"/", nil)
	request.Header.Set("X-Forwarded-For", "6.6.6.6")
	var response *http.Response
	for deadline := time.Now().Add(45 * time.Second); ; time.Sleep(200 * time.Millisecond) {
		if response, err = client.Do(request); err == nil {
			break
		}
		if time.Now().After(deadline) {
			t.Fatalf("no certificate: %v, refused requests: %v", err, aws.refused)
		}
	}
	defer response.Body.Close()
	body, _ := io.ReadAll(response.Body)
	if string(body) != domain+" 127.0.0.1" || response.ProtoMajor != 2 || response.Header.Get("Strict-Transport-Security") == "" {
		t.Errorf("unexpected answer %q %s %v", body, response.Proto, response.Header)
	}
	for deadline := time.Now().Add(10 * time.Second); ; time.Sleep(100 * time.Millisecond) {
		aws.mu.Lock()
		left, changes := len(aws.records), aws.changes
		aws.mu.Unlock()
		if left == 0 {
			break
		}
		if time.Now().After(deadline) {
			t.Fatalf("%d DNS records remain after %d changes", left, changes)
		}
	}
	if len(aws.refused) != 0 {
		t.Errorf("requests outside the AWS policy: %v", aws.refused)
	}
	keys, _ := filepath.Glob(filepath.Join(c.storage, "certificates", "certificates", "*", domain, "*.key"))
	if len(keys) != 1 {
		t.Errorf("the certificate was not saved for the next start: %v", keys)
	}
}

func TestCertificateRequestDoesNotEnd(t *testing.T) {
	tries := 0
	keepTrying(context.Background(), time.Millisecond, func() error {
		if tries++; tries < 3 {
			return errors.New("refused")
		}
		return nil
	})
	if tries != 3 {
		t.Errorf("%d tries", tries)
	}
	ctx, cancel := context.WithCancel(context.Background())
	keepTrying(ctx, time.Hour, func() error { cancel(); return errors.New("stopping") }) // Must return at once.
}

func testConfig(upstream string) config {
	address, _ := url.Parse(upstream)
	return config{domain: domain, upstream: address}
}

func TestProxyHeadersAndHosts(t *testing.T) {
	var seen *http.Request
	app := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { seen = r }))
	handler := proxy(testConfig(app.URL))
	ask := func(host string) *httptest.ResponseRecorder {
		r := httptest.NewRequest("POST", "https://"+host+"/sign-out?a=b", nil)
		r.RemoteAddr = "192.0.2.7:1234"
		r.Header.Set("X-Forwarded-For", "6.6.6.6")
		r.Header.Set("Forwarded", "for=6.6.6.6")
		r.Header.Set("Origin", "https://"+domain)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	if w := ask(domain); w.Code != http.StatusOK {
		t.Fatalf("got %d", w.Code)
	}
	if got := seen.Header.Values("X-Forwarded-For"); len(got) != 1 || got[0] != "192.0.2.7" || seen.Header.Get("Forwarded") != "" {
		t.Errorf("a client can pretend to be %v %s", got, seen.Header.Get("Forwarded"))
	}
	if seen.Host != domain || seen.URL.RequestURI() != "/sign-out?a=b" || seen.Header.Get("Origin") != "https://"+domain {
		t.Errorf("the request changed: %s %s", seen.Host, seen.URL)
	}
	for _, host := range []string{"192.168.1.5", "evil.example", domain + ".evil.example"} {
		if w := ask(host); w.Code != http.StatusMisdirectedRequest {
			t.Errorf("%s returned %d", host, w.Code)
		}
	}
	app.Close()
	if w := ask(domain); w.Code != http.StatusBadGateway {
		t.Errorf("a stopped server returned %d", w.Code)
	}
}

func TestPlainHTTPOnlyRedirects(t *testing.T) {
	handler := redirect(testConfig("http://127.0.0.1:1"))
	for _, c := range []struct {
		method, target string
		status         int
		location       string
	}{
		{"GET", "http://" + domain + "/account?a=b", 308, "https://" + domain + "/account?a=b"},
		{"GET", "http://" + domain + "//evil.example", 308, "https://" + domain + "//evil.example"},
		{"POST", "http://" + domain + "/sign-out", 400, ""},
		{"GET", "http://evil.example/", 400, ""},
	} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(c.method, c.target, nil))
		if w.Code != c.status || w.Header().Get("Location") != c.location {
			t.Errorf("%s %s: %d %s", c.method, c.target, w.Code, w.Header().Get("Location"))
		}
	}
}

func TestSettings(t *testing.T) {
	good := map[string]string{"DEUXMOTS_DOMAIN": domain, "DEUXMOTS_HOSTED_ZONE_ID": zone, "DEUXMOTS_PORT": "8000",
		"AWS_ACCESS_KEY_ID": "a", "AWS_SECRET_ACCESS_KEY": "b"}
	read := func(name, value string) (config, error) {
		return readConfig(func(key string) string {
			if key == name {
				return value
			}
			return good[key]
		})
	}
	c, err := read("", "")
	if err != nil || c.upstream.String() != "http://127.0.0.1:8000" || !strings.Contains(c.authority, "acme-v02") {
		t.Fatalf("%+v %v", c, err)
	}
	if c, err = read("DEUXMOTS_ACME_CA", "staging"); err != nil || !strings.Contains(c.authority, "staging") {
		t.Errorf("%+v %v", c, err)
	}
	for name, values := range map[string][]string{
		"DEUXMOTS_DOMAIN":         {"", "localhost", "https://words.example.org", "192.168.1.5", "*.example.org", "Words.example.org"},
		"DEUXMOTS_HOSTED_ZONE_ID": {"", "words.example.org", "/hostedzone/Z1"}, "DEUXMOTS_PORT": {"", "0", "x", "70000"},
		"AWS_ACCESS_KEY_ID": {""}, "AWS_SECRET_ACCESS_KEY": {""}, "DEUXMOTS_ACME_CA": {"https://evil.example"},
	} {
		for _, value := range values {
			if _, err := read(name, value); err == nil {
				t.Errorf("%s=%q was accepted", name, value)
			}
		}
	}
}
