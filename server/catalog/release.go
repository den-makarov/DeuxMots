// Package catalog serves immutable dictionary releases. It never writes to them.
package catalog

import (
	"cmp"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

var (
	releaseID = regexp.MustCompile(`^[0-9a-f]{64}$`)

	// ErrExpired means the requested release is no longer installed.
	ErrExpired = errors.New("release expired")

	// The same files that verify_release requires for an API release in scripts/dictionary.py.
	required = []string{"release.json", "static/index.html", "static/src/main.js", "static/src/app.js",
		"static/src/provider.js", "static/src/deck.js", "static/style.css", "static/THIRD_PARTY_NOTICES.md"}
)

type card struct {
	group   string
	details json.RawMessage
}

// Release is a verified release indexed for reading.
type Release struct {
	ID         string
	Collection string
	catalog    map[string]json.RawMessage
	groups     map[string][]json.RawMessage
	cards      map[string]card
	media      map[string][]string // Groups that use each recording.
	branches   map[string]string   // Language, level and type of each group.
}

// Store loads releases from a directory and keeps verified ones in memory.
type Store struct {
	directory string
	mu        sync.Mutex
	loaded    map[string]*Release
	failed    map[string]failure
}

type failure struct {
	err   error
	until time.Time
}

// A damaged release is checked again after this time, so requests for it cannot block the others.
const checkAgain = 5 * time.Second

func NewStore(directory string) *Store {
	return &Store{directory: directory, loaded: map[string]*Release{}, failed: map[string]failure{}}
}

// Current returns the release named by the current pointer, which may change while running.
func (s *Store) Current() (*Release, error) {
	raw, err := os.ReadFile(filepath.Join(s.directory, "current"))
	if err != nil {
		return nil, err
	}
	id := strings.TrimSpace(string(raw))
	if !releaseID.MatchString(id) {
		return nil, errors.New("invalid current release pointer")
	}
	return s.Release(id)
}

// Release returns one release and verifies it on first use. Failures are remembered briefly.
func (s *Store) Release(id string) (*Release, error) {
	if !releaseID.MatchString(id) {
		return nil, errors.New("invalid release ID")
	}
	path := filepath.Join(s.directory, id)
	if info, err := os.Stat(path); errors.Is(err, fs.ErrNotExist) || err == nil && !info.IsDir() {
		return nil, ErrExpired
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	if release := s.loaded[id]; release != nil {
		return release, nil
	}
	if last := s.failed[id]; time.Now().Before(last.until) {
		return nil, last.err
	}
	delete(s.failed, id)
	release, err := load(path, id)
	if err != nil {
		s.failed[id] = failure{err, time.Now().Add(checkAgain)}
		return nil, err
	}
	s.loaded[id] = release
	return release, nil
}

func load(path, id string) (*Release, error) {
	// os.Root refuses manifest names and symbolic links that lead outside the release.
	root, err := os.OpenRoot(path)
	if err != nil {
		return nil, err
	}
	defer root.Close()
	raw, err := root.ReadFile("manifest.json")
	if err != nil {
		return nil, err
	}
	var manifest map[string]string
	if err := json.Unmarshal(raw, &manifest); err != nil {
		return nil, fmt.Errorf("manifest: %w", err)
	}
	for _, name := range required {
		if manifest[name] == "" {
			return nil, fmt.Errorf("incomplete release manifest: %s", name)
		}
	}
	var envelope []byte
	for name, want := range manifest {
		content, err := root.ReadFile(name)
		if err != nil {
			return nil, err
		}
		if digest(content) != want {
			return nil, fmt.Errorf("release checksum mismatch: %s", name)
		}
		if name == "release.json" {
			envelope = content
		}
	}
	return parse(envelope, id)
}

func parse(raw []byte, id string) (*Release, error) {
	var top map[string]json.RawMessage
	if err := json.Unmarshal(raw, &top); err != nil {
		return nil, fmt.Errorf("release: %w", err)
	}
	var head struct {
		SchemaVersion int
		Release       string
		Collection    string
		Data          map[string]json.RawMessage
	}
	if err := json.Unmarshal(raw, &head); err != nil {
		return nil, fmt.Errorf("release: %w", err)
	}
	if head.SchemaVersion != 1 || head.Release != id {
		return nil, errors.New("incompatible release identity or schema")
	}
	release := &Release{ID: id, Collection: head.Collection, catalog: map[string]json.RawMessage{},
		groups: map[string][]json.RawMessage{}, cards: map[string]card{}, media: map[string][]string{}, branches: map[string]string{}}
	for _, key := range []string{"schemaVersion", "collection", "release"} {
		release.catalog[key] = top[key]
	}
	for _, key := range []string{"groups", "frenchGroups", "coverage", "curriculum"} {
		if value, ok := head.Data[key]; ok {
			release.catalog[key] = value
		}
	}
	for _, key := range []string{"groups", "frenchGroups"} {
		var groups []struct{ ID, LevelID, TypeID string }
		if err := json.Unmarshal(head.Data[key], &groups); err != nil {
			return nil, fmt.Errorf("%s: %w", key, err)
		}
		for _, group := range groups {
			if release.groups[group.ID] != nil {
				return nil, fmt.Errorf("group %s is repeated", group.ID)
			}
			release.groups[group.ID] = []json.RawMessage{}
			// Groups without these fields belong to the original course, as in src/app.js.
			release.branches[group.ID] = key
			if key == "groups" {
				release.branches[group.ID] += "/" + cmp.Or(group.LevelID, "pre-intermediate") + "/" + cmp.Or(group.TypeID, "words")
			}
		}
	}
	for _, key := range []string{"english", "french"} {
		var cards []json.RawMessage
		if err := json.Unmarshal(head.Data[key], &cards); err != nil {
			return nil, fmt.Errorf("%s: %w", key, err)
		}
		for _, raw := range cards {
			var fields struct {
				ID, GroupID string
				Details     json.RawMessage
				Audio       struct{ Path string }
			}
			if err := json.Unmarshal(raw, &fields); err != nil {
				return nil, fmt.Errorf("%s card: %w", key, err)
			}
			if _, ok := release.groups[fields.GroupID]; !ok {
				return nil, fmt.Errorf("card %s belongs to an unknown group", fields.ID)
			}
			if _, ok := release.cards[fields.ID]; ok {
				return nil, fmt.Errorf("card %s is repeated", fields.ID)
			}
			if fields.Details == nil {
				fields.Details = json.RawMessage("[]")
			}
			release.groups[fields.GroupID] = append(release.groups[fields.GroupID], raw)
			release.cards[fields.ID] = card{group: fields.GroupID, details: fields.Details}
			if name, ok := strings.CutPrefix(fields.Audio.Path, "media/"); ok {
				release.media[name] = append(release.media[name], fields.GroupID)
			}
		}
	}
	return release, nil
}

// readMedia returns a recording only if a card uses it and its content still matches its name.
func (s *Store) readMedia(release *Release, name string) ([]byte, error) {
	if release.media[name] == nil {
		return nil, fs.ErrNotExist
	}
	file, err := os.OpenInRoot(filepath.Join(s.directory, release.ID), "static/media/"+name)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	raw, err := io.ReadAll(file)
	if err != nil {
		return nil, err
	}
	if digest(raw) != strings.TrimSuffix(name, filepath.Ext(name)) {
		return nil, errors.New("recording failed verification")
	}
	return raw, nil
}

func digest(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
