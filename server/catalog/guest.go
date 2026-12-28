package catalog

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/http"
	"net/url"
	"path"
	"strings"
	"unicode"
)

// Guests receive only the fields listed here. A new field in a release stays private until added.
var (
	guestCard = []string{"id", "groupId", "prompt", "meaning", "equivalent", "example", "ipa", "alternatives", "partOfSpeech",
		"unconfirmed", "verification", "chapter", "dictionaryUrl", "explanationFr", "details", "audio"}
	guestGroup    = []string{"id", "title", "levelId", "typeId", "available", "total", "incomplete", "duplicates"}
	guestCoverage = []string{"english", "french"}
)

// guestAccess limits people without an account to the demonstration groups.
type guestAccess struct {
	demo     map[string]bool
	signedIn func(http.ResponseWriter, *http.Request) (bool, error)
	credits  []byte
}

// ReadDemoGroups reads one group ID per line. Text after # is a comment.
func ReadDemoGroups(r io.Reader) ([]string, error) {
	var ids []string
	lines := bufio.NewScanner(r)
	for lines.Scan() {
		id, _, _ := strings.Cut(lines.Text(), "#")
		if id = strings.TrimSpace(id); id != "" {
			ids = append(ids, id)
		}
	}
	return ids, lines.Err()
}

// Restrict limits guests to the demonstration groups. Call it before serving. It returns the IDs
// that the release does not have. Their course branches stay locked.
func (h *Handler) Restrict(release *Release, demo []string,
	signedIn func(http.ResponseWriter, *http.Request) (bool, error)) (missing []string, err error) {
	access := &guestAccess{demo: map[string]bool{}, signedIn: signedIn}
	branches := map[string]string{}
	for _, id := range demo {
		branch, ok := release.branches[id]
		if !ok {
			missing = append(missing, id)
			continue
		}
		if other := branches[branch]; other != "" {
			return nil, fmt.Errorf("demonstration groups %s and %s cover the same level and type", other, id)
		}
		branches[branch] = id
		access.demo[id] = true
	}
	notices, err := fs.ReadFile(h.static, "THIRD_PARTY_NOTICES.md")
	if err != nil {
		return nil, err
	}
	if access.credits, err = release.guestCredits(string(notices), access.demo); err != nil {
		return nil, err
	}
	h.guests = access
	return missing, nil
}

// HasGroup reports whether the current release contains the group.
func (s *Store) HasGroup(id string) bool {
	release, err := s.Current()
	return err == nil && release.groups[id] != nil
}

func (r *Release) guestCatalog(demo map[string]bool) (map[string]any, error) {
	body := r.envelope(map[string]any{"viewer": "guest"})
	if value, ok := r.catalog["curriculum"]; ok {
		body["curriculum"] = value
	}
	coverage, err := pick(r.catalog["coverage"], guestCoverage)
	if err != nil {
		return nil, err
	}
	body["coverage"] = coverage
	for _, key := range []string{"groups", "frenchGroups"} {
		var groups []json.RawMessage
		if err := json.Unmarshal(r.catalog[key], &groups); err != nil {
			return nil, err
		}
		public := make([]map[string]json.RawMessage, len(groups))
		for i, raw := range groups {
			group, err := pick(raw, guestGroup)
			if err != nil {
				return nil, err
			}
			var id string
			if err := json.Unmarshal(group["id"], &id); err != nil {
				return nil, err
			}
			group["access"] = json.RawMessage(`"locked"`)
			if demo[id] {
				group["access"] = json.RawMessage(`"open"`)
			}
			public[i] = group
		}
		body[key] = public
	}
	return body, nil
}

func guestCards(cards []json.RawMessage) ([]map[string]json.RawMessage, error) {
	public := make([]map[string]json.RawMessage, len(cards))
	for i, raw := range cards {
		card, err := pick(raw, guestCard)
		if err != nil {
			return nil, err
		}
		public[i] = card
	}
	return public, nil
}

func pick(raw json.RawMessage, names []string) (map[string]json.RawMessage, error) {
	all, some := map[string]json.RawMessage{}, map[string]json.RawMessage{}
	if len(raw) > 0 {
		if err := json.Unmarshal(raw, &all); err != nil {
			return nil, err
		}
	}
	for _, name := range names {
		if value, ok := all[name]; ok {
			some[name] = value
		}
	}
	return some, nil
}

// guestCredits keeps the general notices and the source links of words on demonstration cards.
// Other links would reveal the words of locked groups, so any link it does not recognize is removed.
func (r *Release) guestCredits(notices string, demo map[string]bool) ([]byte, error) {
	words, removed := map[string]bool{}, false
	add := func(text string) {
		text = normalizeWord(text)
		words[text] = true
		for _, word := range strings.FieldsFunc(text, func(c rune) bool {
			return !unicode.IsLetter(c) && !unicode.IsMark(c) && c != '-' && c != '\''
		}) {
			words[word] = true
		}
	}
	for id := range demo {
		for _, raw := range r.groups[id] {
			var card struct{ Prompt, Equivalent string }
			if err := json.Unmarshal(raw, &card); err != nil {
				return nil, err
			}
			add(card.Prompt)
			add(card.Equivalent)
		}
	}
	var blocks []string
	for block := range strings.SplitSeq(notices, "\n\n") {
		var kept []string
		links, open := 0, 0
		for line := range strings.SplitSeq(block, "\n") {
			if strings.HasPrefix(line, "http://") || strings.HasPrefix(line, "https://") {
				links++
				if !words[wiktionaryWord(line)] {
					removed = true
					continue
				}
				open++
			}
			kept = append(kept, line)
		}
		// A credit of two lines names one source. Without its link it says nothing.
		if links > 0 && open == 0 && len(kept) < 2 && !strings.HasSuffix(strings.Join(kept, ""), ".") {
			continue
		}
		blocks = append(blocks, strings.Join(kept, "\n"))
	}
	if removed {
		blocks = append(blocks, "This page lists sources for the demonstration groups. Sign in to see the sources of the full collection.")
	}
	return []byte(strings.TrimSpace(strings.Join(blocks, "\n\n")) + "\n"), nil
}

// wiktionaryWord returns the entry named by a Wiktionary link, or a value that no card contains.
func wiktionaryWord(link string) string {
	const unknown = "\x00"
	parsed, err := url.Parse(strings.TrimSpace(link))
	if err != nil || !strings.HasSuffix(parsed.Hostname(), ".wiktionary.org") {
		return unknown
	}
	word := parsed.Query().Get("title")
	if word == "" && strings.HasPrefix(parsed.Path, "/wiki/") {
		word = path.Base(parsed.Path)
	}
	if word == "" {
		return unknown
	}
	return normalizeWord(word)
}

func normalizeWord(text string) string {
	return strings.ToLower(strings.TrimSpace(strings.NewReplacer("_", " ", "’", "'").Replace(text)))
}

var errViewer = errors.New("the account could not be checked")

// guest reports whether this request must be limited. If that is unknown, nothing is served.
func (h *Handler) guest(w http.ResponseWriter, r *http.Request) (bool, error) {
	if h.guests == nil {
		return false, nil
	}
	signedIn, err := h.guests.signedIn(w, r)
	if err != nil {
		return true, errors.Join(errViewer, err)
	}
	return !signedIn, nil
}
