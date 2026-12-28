package catalog

import (
	"bytes"
	"encoding/json"
	"errors"
	"io/fs"
	"log/slog"
	"net/http"
	"path"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

var (
	groupPath   = regexp.MustCompile(`^/api/v1/groups/([^/]+)/cards$`)
	detailsPath = regexp.MustCompile(`^/api/v1/cards/([^/]+)/details$`)
	mediaPath   = regexp.MustCompile(`^/media/([0-9a-f]{64}\.(?:ogg|mp3))$`)

	// Only these files are public. Everything else in a release stays private.
	assets = map[string]string{
		"/style.css":              "text/css; charset=utf-8",
		"/favicon.ico":            "image/x-icon",
		"/apple-touch-icon.png":   "image/png",
		"/src/main.js":            "text/javascript; charset=utf-8",
		"/src/app.js":             "text/javascript; charset=utf-8",
		"/src/deck.js":            "text/javascript; charset=utf-8",
		"/src/provider.js":        "text/javascript; charset=utf-8",
		"/about.html":             "text/html; charset=utf-8",
		"/LICENSE":                "text/plain; charset=utf-8",
		"/THIRD_PARTY_NOTICES.md": "text/plain; charset=utf-8",
	}
)

// Handler serves the practice app and read-only release API.
type Handler struct {
	store  *Store
	static fs.FS
	index  []byte
	guests *guestAccess // Nil when accounts are off, so everything is open.
}

// NewHandler fixes the application files at startup. The catalog follows the current release.
func NewHandler(store *Store, static fs.FS) (*Handler, error) {
	index, err := fs.ReadFile(static, "index.html")
	if err != nil {
		return nil, err
	}
	marked := bytes.Replace(index, []byte(`<html lang="en">`), []byte(`<html lang="en" data-source="api">`), 1)
	if bytes.Equal(marked, index) {
		return nil, errors.New("index.html has no place for the API marker")
	}
	return &Handler{store: store, static: static, index: marked}, nil
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "+
		"media-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		w.Header().Set("Allow", "GET, HEAD")
		fail(w, http.StatusMethodNotAllowed, "method_not_allowed", "Only reading is supported")
		return
	}
	switch p := r.URL.Path; {
	case p == "/healthz":
		reply(w, http.StatusOK, map[string]bool{"ready": true})
	case p == "/" || p == "/index.html":
		send(w, "text/html; charset=utf-8", h.index)
	case strings.HasPrefix(p, "/api/") || strings.HasPrefix(p, "/media/"):
		h.release(w, r)
	default:
		h.asset(w, r)
	}
}

func (h *Handler) asset(w http.ResponseWriter, r *http.Request) {
	name := r.URL.Path
	if name == "/apple-touch-icon-precomposed.png" {
		name = "/apple-touch-icon.png"
	}
	kind, ok := assets[name]
	if !ok {
		http.Error(w, "File not found", http.StatusNotFound)
		return
	}
	if name == "/THIRD_PARTY_NOTICES.md" {
		if guest, err := h.guest(w, r); err != nil {
			unavailable(w, err)
			return
		} else if guest {
			send(w, kind, h.guests.credits)
			return
		}
	}
	raw, err := fs.ReadFile(h.static, name[1:])
	if err != nil {
		http.Error(w, "File not found", http.StatusNotFound)
		return
	}
	send(w, kind, raw)
}

func (h *Handler) release(w http.ResponseWriter, r *http.Request) {
	active, err := h.store.Current()
	if err != nil {
		slog.Error("current release", "error", err)
		fail(w, http.StatusServiceUnavailable, "release_unavailable", "No valid published release")
		return
	}
	guest, err := h.guest(w, r)
	if err != nil {
		unavailable(w, err)
		return
	}
	if r.URL.Path == "/api/v1/catalog" {
		h.catalog(w, active, guest)
		return
	}
	group := groupPath.FindStringSubmatch(r.URL.Path)
	details := detailsPath.FindStringSubmatch(r.URL.Path)
	media := mediaPath.FindStringSubmatch(r.URL.Path)
	if group == nil && details == nil && media == nil {
		fail(w, http.StatusNotFound, "not_found", "Unknown resource")
		return
	}
	requested := r.URL.Query()["release"]
	if len(requested) != 1 || !releaseID.MatchString(requested[0]) {
		fail(w, http.StatusBadRequest, "invalid_release", "One valid release parameter is required")
		return
	}
	selected, err := h.store.Release(requested[0])
	switch {
	case errors.Is(err, ErrExpired):
		fail(w, http.StatusGone, "release_expired", "Release unavailable; reload to select the current release")
		return
	case err != nil:
		slog.Error("requested release", "error", err)
		fail(w, http.StatusServiceUnavailable, "release_unavailable", "Release failed verification")
		return
	case selected.Collection != active.Collection:
		fail(w, http.StatusGone, "release_expired", "Release unavailable for this collection")
		return
	}
	if guest && !h.open(selected, group, details, media) {
		fail(w, http.StatusForbidden, "sign_in_required", "Sign in to use this group")
		return
	}
	switch {
	case group != nil:
		cards, ok := selected.groups[group[1]]
		if !ok {
			fail(w, http.StatusNotFound, "not_found", "Unknown group")
			return
		}
		var body any = cards
		if guest {
			if body, err = guestCards(cards); err != nil {
				unavailable(w, err)
				return
			}
		}
		reply(w, http.StatusOK, selected.envelope(map[string]any{"groupId": group[1], "cards": body}))
	case details != nil:
		card, ok := selected.cards[details[1]]
		if !ok {
			fail(w, http.StatusNotFound, "not_found", "Unknown resource")
			return
		}
		reply(w, http.StatusOK, selected.envelope(map[string]any{"cardId": details[1], "details": card.details}))
	default:
		raw, err := h.store.readMedia(selected, media[1])
		if errors.Is(err, fs.ErrNotExist) {
			fail(w, http.StatusNotFound, "not_found", "Unknown resource")
			return
		}
		if err != nil {
			slog.Error("recording", "error", err)
			fail(w, http.StatusServiceUnavailable, "media_unavailable", "Audio failed verification")
			return
		}
		kind := "audio/mpeg"
		if path.Ext(media[1]) == ".ogg" {
			kind = "audio/ogg"
		}
		send(w, kind, raw)
	}
}

// open reports whether a guest may read the requested item. Items that do not exist count as locked.
func (h *Handler) open(release *Release, group, details, media []string) bool {
	switch {
	case group != nil:
		return h.guests.demo[group[1]]
	case details != nil:
		return h.guests.demo[release.cards[details[1]].group]
	default:
		return slices.ContainsFunc(release.media[media[1]], func(id string) bool { return h.guests.demo[id] })
	}
}

func (h *Handler) catalog(w http.ResponseWriter, release *Release, guest bool) {
	switch {
	case guest:
		body, err := release.guestCatalog(h.guests.demo)
		if err != nil {
			unavailable(w, err)
			return
		}
		reply(w, http.StatusOK, body)
	case h.guests != nil:
		body := map[string]any{"viewer": "learner"}
		for key, value := range release.catalog {
			body[key] = value
		}
		reply(w, http.StatusOK, body)
	default:
		reply(w, http.StatusOK, release.catalog)
	}
}

func unavailable(w http.ResponseWriter, err error) {
	slog.Error("access", "error", err)
	fail(w, http.StatusServiceUnavailable, "temporarily_unavailable", "Try again later")
}

func (r *Release) envelope(body map[string]any) map[string]any {
	for _, key := range []string{"schemaVersion", "collection", "release"} {
		body[key] = r.catalog[key]
	}
	return body
}

func send(w http.ResponseWriter, kind string, raw []byte) {
	w.Header().Set("Content-Type", kind)
	w.Header().Set("Content-Length", strconv.Itoa(len(raw)))
	w.Write(raw) // net/http omits the body for HEAD.
}

func reply(w http.ResponseWriter, status int, body any) {
	var buffer bytes.Buffer
	encoder := json.NewEncoder(&buffer)
	encoder.SetEscapeHTML(false)
	if err := encoder.Encode(body); err != nil {
		slog.Error("encode response", "error", err)
		http.Error(w, "Internal error", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Content-Length", strconv.Itoa(buffer.Len()))
	w.WriteHeader(status)
	w.Write(buffer.Bytes())
}

func fail(w http.ResponseWriter, status int, code, message string) {
	reply(w, status, map[string]any{"error": map[string]string{"code": code, "message": message}})
}
