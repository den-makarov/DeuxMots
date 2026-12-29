import { createDeck } from './deck.js';

export function mountApp(document, data, provider = null, requested = null) {
  const $ = id => document.getElementById(id);
  const language = $('language');
  const group = $('group');
  const groupPage = $('group-page');
  const pageSize = 10;
  const level = $('level');
  const type = $('type');
  const curriculum = data?.curriculum || {
    levels: [{ id: 'pre-intermediate', title: 'Pre-intermediate' }],
    types: [{ id: 'words', title: 'Words' }],
    levelId: 'pre-intermediate', typeId: 'words'
  };
  const levelOf = item => item.levelId ?? 'pre-intermediate';
  const typeOf = item => item.typeId ?? 'words';
  let playableGroups;
  let deck;
  let current;
  let generation = 0;
  let mustReload = false;
  let audio;
  // The server refuses the cards of locked groups. This only explains why.
  const isLocked = item => item?.access === 'locked';
  function stopAudio() {
    if (audio) { audio.pause(); audio = null; }
    $('audio-status').hidden = true;
  }

  function selectedGroups() {
    if (language.value === 'fr') return data.frenchGroups;
    return data.groups.filter(item => levelOf(item) === level.value && typeOf(item) === type.value);
  }

  function setOptional(id, text) {
    $(id).textContent = text || '';
    $(id).hidden = !text;
  }

  function renderAlternatives(card) {
    const list = $('sense-list');
    list.replaceChildren();
    const senses = Array.isArray(card.alternatives)
      ? card.alternatives.filter(s => typeof s?.meaning === 'string' && s.meaning.trim()) : [];
    $('other-meanings').hidden = !senses.length;
    for (const sense of senses) {
      const item = document.createElement('li');
      const gloss = document.createElement('strong');
      gloss.textContent = [sense.pos, sense.meaning].filter(Boolean).join(' · ');
      item.append(gloss);
      for (const [text, lang] of [[sense.equivalent, 'fr'], [sense.example, 'en']]) {
        if (typeof text !== 'string' || !text) continue;
        const line = document.createElement('p');
        line.textContent = text;
        line.lang = lang;
        item.append(line);
      }
      list.append(item);
    }
  }

  function showCard() {
    stopAudio();
    current = deck.next();
    $('play-audio').hidden = !current.audio;
    $('play-audio').textContent = current.audio?.dialect ? `Play pronunciation (${current.audio.dialect})` : 'Play pronunciation';
    $('more-details').open = false;
    $('more-details').hidden = !current.details?.length;
    $('details-content').replaceChildren();
    for (const detail of current.details || []) {
      const paragraph = document.createElement('p');
      const labels = { example: 'Additional example', meaning: 'Meaning note', grammar: 'Grammar', audio: 'Pronunciation' };
      const label = detail.scope === 'alternative' ? 'Alternative meaning' : labels[detail.kind];
      paragraph.textContent = label ? `${label} · ${detail.text}` : detail.text;
      paragraph.lang = detail.language || 'en';
      $('details-content').append(paragraph);
      const credit = document.createElement('small');
      credit.textContent = `${detail.attribution} (${detail.license}) `;
      $('details-content').append(credit);
      if (detail.source?.startsWith('https://')) {
        const source = document.createElement('a');
        source.href = detail.source;
        source.textContent = 'Source';
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        $('details-content').append(source);
      }
    }
    const english = language.value === 'en';
    $('prompt-language').textContent = current.batch && !current.verification ? 'UNVERIFIED DRAFT' : english ? 'ENGLISH' : 'FRANÇAIS';
    const starred = key => current[key] && current.unconfirmed?.includes(key) ? `${current[key]} *` : current[key];
    const notes = [];
    const names = { meaning: 'meaning', equivalent: 'French', example: 'example', ipa: 'IPA' };
    if (current.batch && !current.verification) {
      for (const [label, keys] of [
        ['Suggested', current.proposed],
        ['Check locally', Object.keys(names).filter(key => !current[key] && !current.network.includes(key))],
        ['Needs research', current.network]
      ]) {
        if (keys.length) notes.push(label + ' · ' + keys.map(key => names[key]).join(', '));
      }
      if (!notes.length) notes.push('Verify all four fields');
    }
    setOptional('review-note', notes.join(' — '));
    $('prompt-word').textContent = current.prompt;
    $('prompt-word').lang = english ? 'en' : 'fr';
    $('card-reference').textContent = `Word reference: ${current.id.toUpperCase()}`;
    setOptional('prompt-ipa', current.ipa ? `/${current.ipa}/` : '');
    renderAlternatives(current);
    $('answer-label').textContent = english
      ? ['MEANING', current.partOfSpeech?.toUpperCase()].filter(Boolean).join(' · ') : 'ENGLISH';
    $('answer-word').textContent = english ? starred('meaning') || 'Meaning pending review' : current.equivalent;
    $('answer-word').lang = 'en';
    setOptional('meaning-extra', english ? '' : current.meaning);
    setOptional('equivalent', english ? starred('equivalent') : '');
    $('equivalent-block').hidden = !english || !current.equivalent;
    setOptional('example', current.example);
    $('example').lang = english ? 'en' : 'fr';
    $('example-block').hidden = !current.example;
    setOptional('explanation-fr', english ? '' : current.explanationFr);
    setOptional('verification', current.unconfirmed?.length ? `* ${current.verification}` : '');
    // Back-translation lets a learner without French compare the result with the meaning.
    const check = english && current.unconfirmed?.includes('equivalent');
    $('translate-block').hidden = !check;
    if (check) $('translate').href = `https://translate.google.com/?sl=fr&tl=en&op=translate&text=${encodeURIComponent(current.equivalent)}`;
    else $('translate').removeAttribute('href');
    const dictionary = $('dictionary');
    // Oxford lookups suit single words, not phrases, collocations or phrasal verbs.
    const headword = current.prompt.trim().replace(/^(the|an?)\s+/i, '');
    const url = english
      ? !/\s/.test(headword) && `https://www.oxfordlearnersdictionaries.com/search/english/?q=${encodeURIComponent(headword)}`
      : (/^https:\/\//.test(current.dictionaryUrl) ? current.dictionaryUrl : `https://www.larousse.fr/dictionnaires/francais/${encodeURIComponent(current.prompt)}`);
    dictionary.hidden = !url;
    if (url) dictionary.href = url;
    else dictionary.removeAttribute('href');
    $('dictionary-name').textContent = english ? 'Oxford Dictionary' : 'Larousse';
    $('answer').hidden = true;
    $('hint').hidden = false;
    $('reveal').disabled = false;
    $('reveal').setAttribute('aria-expanded', 'false');
  }

  function showLocked() {
    for (const id of ['answer', 'flashcard', 'card-reference', 'empty', 'error', 'retry']) $(id).hidden = true;
    $('reveal').disabled = true;
    $('next').disabled = true;
    $('coverage').textContent = '';
    $('locked').hidden = false;
    $('continue-guest').hidden = data.viewer !== 'guest' || ![...data.groups, ...data.frenchGroups].some(item => item.available && !isLocked(item));
    $('practice').setAttribute('aria-busy', 'false');
  }

  function continueAsGuest() {
    // Prefer the free group of the chosen level, then of the language.
    const open = items => items.find(item => item.available && !isLocked(item));
    const sameLanguage = language.value === 'fr' ? data.frenchGroups : data.groups;
    openGroup(open(selectedGroups()) || open(sameLanguage) || open([...data.groups, ...data.frenchGroups]));
    group.focus();
  }

  function openGroup(item) {
    language.value = data.frenchGroups.includes(item) ? 'fr' : 'en';
    return changeLanguage(item);
  }

  function resetDeck() {
    const request = ++generation;
    stopAudio();
    $('locked').hidden = true;
    $('retry').hidden = true;
    $('reveal').setAttribute('aria-expanded', 'false');
    $('practice-caption').textContent = selectedGroups().find(item => item.id === group.value)?.title || 'Vocabulary';
    if (isLocked(selectedGroups().find(item => item.id === group.value))) return showLocked();
    if (provider && group.value) {
      $('answer').hidden = true;
      $('flashcard').hidden = true;
      $('card-reference').hidden = true;
      $('empty').hidden = true;
      $('error').hidden = true;
      $('reveal').disabled = true;
      $('next').disabled = true;
      $('practice').setAttribute('aria-busy', 'true');
      $('coverage').textContent = 'Loading words…';
      const key = language.value === 'en' ? 'english' : 'french';
      return provider.cards(group.value).then(cards => {
        if (request !== generation) return;
        data[key] = cards;
        renderDeck();
      }).catch(error => {
        if (request !== generation) return;
        if (error.signIn) return showLocked(); // The session ended while the page was open.
        $('error').textContent = error.message;
        $('error').hidden = false;
        // This page is pinned to its release, so retrying cannot help once that release is gone.
        mustReload = !!error.permanent;
        $('retry').textContent = mustReload ? 'Reload page' : 'Try again';
        $('retry').hidden = false;
        $('coverage').textContent = '';
      }).finally(() => {
        if (request === generation) $('practice').setAttribute('aria-busy', 'false');
      });
    }
    $('practice').setAttribute('aria-busy', 'false');
    renderDeck();
  }

  function renderDeck() {
    const english = language.value === 'en';
    const cards = (english ? data.english : data.french).filter(card => card.groupId === group.value);
    const selected = selectedGroups().find(item => item.id === group.value);
    const coverage = selected;
    const notes = [`${cards.length} ${cards.length === 1 ? 'word' : 'words'} available`];
    if (selected?.batches && !selected.verification) notes.push('Local review · unverified drafts');
    if (coverage?.incomplete) notes.push(`${coverage.incomplete} ${coverage.incomplete === 1 ? 'entry' : 'entries'} not ready yet`);
    if (coverage?.duplicates) notes.push(`${coverage.duplicates} repeated entries combined`);
    $('coverage').textContent = notes.join(' · ');
    $('practice-caption').textContent = selected?.title || (english ? 'English vocabulary' : 'French vocabulary');
    $('error').hidden = true;
    $('empty').hidden = cards.length > 0;
    $('flashcard').hidden = !cards.length;
    $('card-reference').hidden = !cards.length;
    $('reveal').disabled = !cards.length;
    $('next').disabled = !cards.length;
    if (!cards.length) return;
    deck = createDeck(cards);
    showCard();
  }

  function choose(select, items, preferred) {
    select.replaceChildren();
    for (const item of items) {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = item.title;
      select.append(option);
    }
    select.value = items.find(item => item.id === preferred)?.id || items[0]?.id || '';
    select.disabled = items.length < 2;
    $(`${select.id}-control`).hidden = select.disabled;
  }

  // Each step keeps the wanted group, if there is one, and otherwise opens the first usable group.
  function changeLanguage(wanted) {
    const levels = language.value === 'en' ? curriculum.levels.filter(candidate =>
      data.groups.some(item => item.available && levelOf(item) === candidate.id)) : [];
    choose(level, levels, wanted ? levelOf(wanted) : curriculum.levelId);
    return changeLevel(wanted ? typeOf(wanted) : curriculum.typeId, wanted);
  }

  function changeLevel(preferred, wanted) {
    const types = curriculum.types.filter(candidate => data.groups.some(item =>
      item.available && levelOf(item) === level.value && typeOf(item) === candidate.id));
    choose(type, types, types.some(item => item.id === preferred) ? preferred : curriculum.typeId);
    return changeType(wanted);
  }

  function changeType(wanted) {
    const english = language.value === 'en';
    const levelName = curriculum.levels.find(item => item.id === level.value)?.title;
    const typeName = curriculum.types.find(item => item.id === type.value)?.title;
    setOptional('course-path', english && levelName && typeName ? `English › ${levelName} › ${typeName}` : '');
    $('group-control').hidden = false;
    $('group-label').textContent = english ? 'ENGLISH GROUP' : 'FRENCH GROUP';
    playableGroups = selectedGroups().filter(item => item.available);
    const pages = [];
    for (let start = 0; start < playableGroups.length; start += pageSize) {
      const end = Math.min(start + pageSize, playableGroups.length);
      const range = end === start + 1 ? end : `${start + 1}–${end}`;
      pages.push({ id: String(start), title: `${range} · ${playableGroups[start].title}` });
    }
    const target = playableGroups.includes(wanted) ? wanted : playableGroups.find(item => !isLocked(item));
    const index = Math.max(0, playableGroups.indexOf(target));
    choose(groupPage, pages, String(index - index % pageSize));
    return changeGroupPage(target);
  }

  function changeGroupPage(wanted) {
    const start = Number(groupPage.value);
    const groups = playableGroups.slice(start, start + pageSize);
    group.replaceChildren();
    for (const item of groups) {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = isLocked(item) ? `🔒 ${item.title} (${item.available}) · sign in` : `${item.title} (${item.available})`;
      group.append(option);
    }
    group.disabled = groups.length === 0;
    group.value = (groups.includes(wanted) ? wanted : groups.find(item => !isLocked(item)) || groups[0])?.id || '';
    return resetDeck();
  }

  try {
    if (!data || !Array.isArray(data.groups) || !Array.isArray(data.frenchGroups) || !Array.isArray(data.english) || !Array.isArray(data.french) || !data.coverage?.french) {
      throw new Error('The dictionary data is invalid.');
    }
    language.disabled = false;
    $('practice').setAttribute('aria-busy', 'false');
    if (data.viewer) {
      $('account-link').textContent = data.viewer === 'guest' ? 'Sign in' : 'Account';
      $('account-link').hidden = false;
      $('header-note').hidden = true;
    }
    openGroup([...data.groups, ...data.frenchGroups].find(item => item.available && item.id === requested));
    $('sign-in').addEventListener('click', () =>
      document.defaultView.location.assign(`/auth/google/start?group=${encodeURIComponent(group.value)}`));
    $('continue-guest').addEventListener('click', continueAsGuest);
    $('reveal').addEventListener('click', () => {
      $('answer').hidden = false;
      $('hint').hidden = true;
      $('reveal').setAttribute('aria-expanded', 'true');
      // Keep focus on the reveal control for keyboard and screen-reader users.
    });
    $('next').addEventListener('click', showCard);
    $('retry').addEventListener('click', () => mustReload ? document.defaultView.location.reload() : resetDeck());
    $('play-audio').addEventListener('click', async () => {
      stopAudio();
      if (!current?.audio) return;
      const playingCard = current;
      let playback;
      const failed = () => {
        if (audio !== playback || current !== playingCard) return;
        $('audio-status').textContent = 'Pronunciation is unavailable. You can keep practicing.';
        $('audio-status').hidden = false;
      };
      try {
        playback = new globalThis.Audio(current.audio.path);
        audio = playback;
        playback.addEventListener('error', failed);
        await playback.play();
      } catch {
        if (!playback) playback = null;
        failed();
      }
    });
    language.addEventListener('change', () => changeLanguage());
    level.addEventListener('change', () => changeLevel(type.value));
    type.addEventListener('change', () => changeType());
    groupPage.addEventListener('change', () => changeGroupPage());
    group.addEventListener('change', resetDeck);
  } catch (error) {
    $('error').textContent = `We couldn’t load the flashcards. ${error.message}`;
    $('error').hidden = false;
    $('practice').setAttribute('aria-busy', 'false');
    $('coverage').textContent = '';
    $('flashcard').hidden = true;
    $('card-reference').hidden = true;
    $('reveal').disabled = true;
    $('next').disabled = true;
    language.disabled = true;
    group.disabled = true;
  }

}
