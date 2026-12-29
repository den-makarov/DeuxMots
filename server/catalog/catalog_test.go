package catalog

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

const recording = "OggS synthetic"

// publish writes a small synthetic release in the format of scripts/dictionary.py.
func publish(t *testing.T, root, id, collection string) {
	t.Helper()
	audio := digest([]byte(recording)) + ".ogg"
	files := map[string]string{
		"release.json": `{"schemaVersion":1,"release":"` + id + `","collection":"` + collection + `","data":{
			"groups":[{"id":"en-a","title":"A & <B>"},{"id":"en-empty","title":"Empty"}],"frenchGroups":[{"id":"fr-a","title":"É"}],
			"coverage":{},"curriculum":{"levels":[]},
			"english":[{"id":"en:1","groupId":"en-a","prompt":"one","audio":{"path":"media/` + audio + `"}},
				{"id":"en:advanced:1","groupId":"en-a","prompt":"two","details":[{"text":"note"}]}],
			"french":[{"id":"fr:1","groupId":"fr-a","prompt":"été"}]}}`,
		"static/index.html":             `<html lang="en">`,
		"static/media/" + audio:         recording,
		"static/release-media.json":     `[]`,
		"static/THIRD_PARTY_NOTICES.md": "notices",
	}
	for _, name := range required {
		if _, ok := files[name]; !ok {
			files[name] = name
		}
	}
	manifest := map[string]string{}
	for name, content := range files {
		path := filepath.Join(root, id, name)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		write(t, path, content)
		manifest[name] = digest([]byte(content))
	}
	raw, _ := json.Marshal(manifest)
	write(t, filepath.Join(root, id, "manifest.json"), string(raw))
	write(t, filepath.Join(root, "current"), id+"\n")
}

func write(t *testing.T, path, content string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}

func id(letter string) string { return strings.Repeat(letter, 64) }

func handler(t *testing.T, root, release string) *Handler {
	t.Helper()
	h, err := NewHandler(NewStore(root), os.DirFS(filepath.Join(root, release, "static")))
	if err != nil {
		t.Fatal(err)
	}
	return h
}

func get(h http.Handler, method, target string) *httptest.ResponseRecorder {
	w := httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest(method, target, nil))
	return w
}

func TestRoutes(t *testing.T) {
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	audio := "/media/" + digest([]byte(recording)) + ".ogg"
	for _, c := range []struct {
		target string
		status int
		want   string
	}{
		{"/healthz", 200, `"ready":true`},
		{"/", 200, `data-source="api"`},
		{"/style.css", 200, "static/style.css"},
		{"/api/v1/catalog", 200, `A & <B>`},
		{"/api/v1/groups/en-a/cards?release=" + a, 200, `"prompt":"two"`},
		{"/api/v1/groups/en-empty/cards?release=" + a, 200, `"cards":[]`},
		{"/api/v1/cards/en:advanced:1/details?release=" + a, 200, `"text":"note"`},
		{"/api/v1/cards/en%3A1/details?release=" + a, 200, `"details":[]`},
		{audio + "?release=" + a, 200, recording},
		{audio, 400, "invalid_release"},
		{"/api/v1/groups/en-a/cards", 400, "invalid_release"},
		{"/api/v1/groups/en-a/cards?release=../current", 400, "invalid_release"},
		{"/api/v1/groups/en-a/cards?release=" + a + "&release=" + a, 400, "invalid_release"},
		{"/api/v1/groups/en-a/cards?release=" + id("0"), 410, "release_expired"},
		{"/api/v1/groups/none/cards?release=" + a, 404, "Unknown group"},
		{"/api/v1/cards/en:9/details?release=" + a, 404, "not_found"},
		{"/api/v1/other", 404, "not_found"},
		{"/media/" + id("1") + ".mp3?release=" + a, 404, "not_found"},
		{"/release.json", 404, "not found"},
		{"/release-media.json", 404, "not found"},
		{"/src/dictionaries.generated.js", 404, "not found"},
		{"/src/../../release.json", 404, "not found"},
		{"/%2e%2e/release.json", 404, "not found"},
	} {
		w := get(h, "GET", c.target)
		if w.Code != c.status || !strings.Contains(w.Body.String(), c.want) {
			t.Errorf("%s: got %d %.120q, want %d %q", c.target, w.Code, w.Body, c.status, c.want)
		}
		if w.Header().Get("Cache-Control") != "no-store" || w.Header().Get("X-Content-Type-Options") != "nosniff" {
			t.Errorf("%s: missing safety headers", c.target)
		}
	}
	if w := get(h, "POST", "/api/v1/catalog"); w.Code != http.StatusMethodNotAllowed {
		t.Errorf("POST returned %d", w.Code)
	}
}

func TestReleaseChangesAndCollections(t *testing.T) {
	root, a, b, other := t.TempDir(), id("a"), id("b"), id("c")
	publish(t, root, other, "other")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	cards := "/api/v1/groups/en-a/cards?release="
	if w := get(h, "GET", cards+other); w.Code != http.StatusGone {
		t.Errorf("another collection returned %d", w.Code)
	}
	publish(t, root, b, "test")
	if w := get(h, "GET", "/api/v1/catalog"); !strings.Contains(w.Body.String(), b) {
		t.Error("catalog did not follow the new release")
	}
	if w := get(h, "GET", cards+a); w.Code != 200 {
		t.Errorf("retained release returned %d", w.Code)
	}
	if err := os.RemoveAll(filepath.Join(root, a)); err != nil {
		t.Fatal(err)
	}
	if w := get(h, "GET", cards+a); w.Code != http.StatusGone {
		t.Errorf("removed release returned %d", w.Code)
	}
	write(t, filepath.Join(root, "current"), "../b")
	if w := get(h, "GET", "/api/v1/catalog"); w.Code != http.StatusServiceUnavailable {
		t.Errorf("invalid pointer returned %d", w.Code)
	}
}

func TestDamagedReleasesAreRefused(t *testing.T) {
	a := id("a")
	outside := filepath.Join(t.TempDir(), "secret")
	write(t, outside, "secret")
	for name, damage := range map[string]func(folder string){
		"changed file":     func(f string) { write(t, filepath.Join(f, "static/style.css"), "changed") },
		"missing file":     func(f string) { os.Remove(filepath.Join(f, "static/src/app.js")) },
		"missing manifest": func(f string) { os.Remove(filepath.Join(f, "manifest.json")) },
		"empty manifest":   func(f string) { write(t, filepath.Join(f, "manifest.json"), "{}") },
		"outside link": func(f string) {
			os.Remove(filepath.Join(f, "static/style.css"))
			os.Symlink(outside, filepath.Join(f, "static/style.css"))
		},
		"wrong identity": func(f string) { os.Rename(f, filepath.Join(filepath.Dir(f), id("d"))) },
	} {
		root := t.TempDir()
		publish(t, root, a, "test")
		damage(filepath.Join(root, a))
		target := a
		if name == "wrong identity" {
			target = id("d")
		}
		if _, err := NewStore(root).Release(target); err == nil {
			t.Errorf("%s was accepted", name)
		}
	}
}

func TestDamagedReleaseIsCheckedOnceInAWhile(t *testing.T) {
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	style := filepath.Join(root, a, "static/style.css")
	good, err := os.ReadFile(style)
	if err != nil {
		t.Fatal(err)
	}
	write(t, style, "changed")
	store := NewStore(root)
	if _, err := store.Release(a); err == nil {
		t.Fatal("a damaged release was accepted")
	}
	write(t, style, string(good))
	if _, err := store.Release(a); err == nil {
		t.Error("the release was read again at once")
	}
	last := store.failed[a]
	last.until = time.Now()
	store.failed[a] = last
	if _, err := store.Release(a); err != nil {
		t.Errorf("a repaired release is refused: %v", err)
	}
}

func TestDamagedRecordingIsNotServed(t *testing.T) {
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	get(h, "GET", "/api/v1/catalog")
	name := digest([]byte(recording)) + ".ogg"
	write(t, filepath.Join(root, a, "static/media", name), "changed")
	if w := get(h, "GET", "/media/"+name+"?release="+a); w.Code != http.StatusServiceUnavailable {
		t.Errorf("damaged recording returned %d", w.Code)
	}
}

func TestConcurrentFirstRequests(t *testing.T) {
	root, a := t.TempDir(), id("a")
	publish(t, root, a, "test")
	h := handler(t, root, a)
	var wait sync.WaitGroup
	for range 20 {
		wait.Go(func() {
			if w := get(h, "GET", "/api/v1/groups/en-a/cards?release="+a); w.Code != 200 {
				t.Errorf("returned %d", w.Code)
			}
		})
	}
	wait.Wait()
}
