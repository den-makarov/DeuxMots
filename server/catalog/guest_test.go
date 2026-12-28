package catalog

import (
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// restricted returns a handler for guests. The viewer can be changed through the returned pointer.
func restricted(t *testing.T, demo ...string) (h *Handler, a string, viewer *struct {
	signedIn bool
	err      error
}) {
	t.Helper()
	root := t.TempDir()
	a = id("a")
	publish(t, root, a, "test")
	h = handler(t, root, a)
	release, err := h.store.Current()
	if err != nil {
		t.Fatal(err)
	}
	viewer = &struct {
		signedIn bool
		err      error
	}{}
	_, err = h.Restrict(release, demo, func(http.ResponseWriter, *http.Request) (bool, error) { return viewer.signedIn, viewer.err })
	if err != nil {
		t.Fatal(err)
	}
	return h, a, viewer
}

func TestGuestAccess(t *testing.T) {
	h, a, viewer := restricted(t, "fr-a")
	audio := "/media/" + digest([]byte(recording)) + ".ogg?release=" + a
	for _, c := range []struct {
		target         string
		guest, learner int
	}{
		{"/", 200, 200}, {"/about.html", 404, 404}, {"/healthz", 200, 200}, {"/api/v1/catalog", 200, 200},
		{"/api/v1/groups/fr-a/cards?release=" + a, 200, 200},
		{"/api/v1/cards/fr:1/details?release=" + a, 200, 200},
		{"/api/v1/groups/en-a/cards?release=" + a, 403, 200},
		{"/api/v1/groups/en-empty/cards?release=" + a, 403, 200},
		{"/api/v1/cards/en:1/details?release=" + a, 403, 200},
		{audio, 403, 200},
		{"/api/v1/groups/none/cards?release=" + a, 403, 404},
		{"/api/v1/cards/none/details?release=" + a, 403, 404},
		{"/api/v1/groups/en-a/cards?release=" + id("0"), 410, 410},
	} {
		for _, method := range []string{"GET", "HEAD"} {
			viewer.signedIn = false
			if w := get(h, method, c.target); w.Code != c.guest {
				t.Errorf("guest %s %s: %d", method, c.target, w.Code)
			}
			viewer.signedIn = true
			if w := get(h, method, c.target); w.Code != c.learner {
				t.Errorf("learner %s %s: %d", method, c.target, w.Code)
			}
		}
	}
	viewer.signedIn, viewer.err = true, errors.New("database unavailable")
	for _, target := range []string{"/api/v1/catalog", "/api/v1/groups/en-a/cards?release=" + a, "/THIRD_PARTY_NOTICES.md"} {
		if w := get(h, "GET", target); w.Code != http.StatusServiceUnavailable {
			t.Errorf("%s without a session check returned %d", target, w.Code)
		}
	}
}

func TestOldReleasesFollowTheSameRules(t *testing.T) {
	h, a, _ := restricted(t, "en-a")
	publish(t, h.store.directory, id("b"), "test")
	if w := get(h, "GET", "/api/v1/groups/fr-a/cards?release="+a); w.Code != http.StatusForbidden {
		t.Errorf("old release returned %d", w.Code)
	}
	if w := get(h, "GET", "/api/v1/groups/en-a/cards?release="+a); w.Code != http.StatusOK {
		t.Errorf("old demonstration returned %d", w.Code)
	}
}

func TestGuestDataContainsOnlyPublicFields(t *testing.T) {
	h, _, viewer := restricted(t, "en-a")
	raw := get(h, "GET", "/api/v1/catalog").Body.Bytes()
	var catalog struct {
		Viewer   string
		Groups   []map[string]any
		Coverage map[string]any
	}
	if err := json.Unmarshal(raw, &catalog); err != nil {
		t.Fatal(err)
	}
	if catalog.Viewer != "guest" || catalog.Groups[0]["access"] != "open" || catalog.Groups[1]["access"] != "locked" {
		t.Errorf("unexpected catalog %s", raw)
	}
	cards, err := guestCards([]json.RawMessage{json.RawMessage(`{"id":"x","prompt":"word","batch":"b","proposed":["meaning"],"network":[],"note":"internal"}`)})
	if got, _ := json.Marshal(cards); err != nil || string(got) != `[{"id":"x","prompt":"word"}]` {
		t.Errorf("guest card is %s", got)
	}
	viewer.signedIn = true
	if body := get(h, "GET", "/api/v1/catalog").Body.String(); !strings.Contains(body, `"viewer":"learner"`) || strings.Contains(body, `"access"`) {
		t.Errorf("learner catalog is %s", body)
	}
}

func TestDemonstrationGroupList(t *testing.T) {
	ids, err := ReadDemoGroups(strings.NewReader("# comment\n en-a # words\n\nfr-a\n"))
	if err != nil || strings.Join(ids, ",") != "en-a,fr-a" {
		t.Fatalf("%v %v", ids, err)
	}
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	release, _ := h.store.Current()
	guest := func(http.ResponseWriter, *http.Request) (bool, error) { return false, nil }
	if _, err := h.Restrict(release, []string{"en-a", "en-empty"}, guest); err == nil {
		t.Error("two groups of one level and type were accepted")
	}
	missing, err := h.Restrict(release, []string{"gone", "fr-a"}, guest)
	if err != nil || len(missing) != 1 || missing[0] != "gone" {
		t.Errorf("%v %v", missing, err)
	}
	if w := get(h, "GET", "/api/v1/groups/gone/cards?release="+a); w.Code != http.StatusForbidden {
		t.Errorf("missing group returned %d", w.Code)
	}
}

func TestGuestCreditsHideOtherWords(t *testing.T) {
	release := &Release{groups: map[string][]json.RawMessage{
		"demo":   {json.RawMessage(`{"prompt":"ice cream","equivalent":"l’été"}`)},
		"locked": {json.RawMessage(`{"prompt":"secret","equivalent":"caché"}`)}}}
	notices := strings.Join([]string{"# Notices\n\nSee [WikiPron](https://github.com/x).",
		"Contributors — CC BY-SA 4.0\nhttps://en.wiktionary.org/wiki/secret",
		"Contributors — CC BY-SA 4.0\nhttps://en.wiktionary.org/wiki/ice_cream",
		"Drafts include sources for reference only.\nhttps://en.wiktionary.org/wiki/cream#English\nhttps://en.wiktionary.org/w/index.php?title=secret&action=history\n" +
			"https://fr.wiktionary.org/wiki/l%27%C3%A9t%C3%A9\nhttps://fr.wiktionary.org/wiki/cach%C3%A9\nhttps://tatoeba.org/sentences/show/1\nhttps://example.org/secret",
		"Example sentences are by Tatoeba contributors."}, "\n\n")
	raw, err := release.guestCredits(notices, map[string]bool{"demo": true})
	if err != nil {
		t.Fatal(err)
	}
	got := string(raw)
	for _, want := range []string{"WikiPron", "wiki/ice_cream", "wiki/cream#English", "l%27%C3%A9t%C3%A9", "Tatoeba contributors", "Sign in to see"} {
		if !strings.Contains(got, want) {
			t.Errorf("%s is missing in %s", want, got)
		}
	}
	for _, hidden := range []string{"secret", "cach", "tatoeba.org", "example.org"} {
		if strings.Contains(got, hidden) {
			t.Errorf("%s is visible", hidden)
		}
	}
	if strings.Count(got, "Contributors —") != 1 {
		t.Error("a credit without its source remains")
	}
}

func TestCreditsRoute(t *testing.T) {
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	// The page is prepared at startup from the application files.
	h.static = os.DirFS(filepath.Join(root, a, "static"))
	release, _ := h.store.Current()
	signedIn := false
	if _, err := h.Restrict(release, nil, func(http.ResponseWriter, *http.Request) (bool, error) { return signedIn, nil }); err != nil {
		t.Fatal(err)
	}
	h.guests.credits = []byte("reduced")
	if body := get(h, "GET", "/THIRD_PARTY_NOTICES.md").Body.String(); body != "reduced" {
		t.Errorf("guest credits are %q", body)
	}
	signedIn = true
	if body := get(h, "GET", "/THIRD_PARTY_NOTICES.md").Body.String(); body != "notices" {
		t.Errorf("learner credits are %q", body)
	}
}
