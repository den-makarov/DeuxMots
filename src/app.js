import { createDeck } from './deck.js';

export function mountApp(document, data) {
  const $ = id => document.getElementById(id);
  const language = $('language');
  const group = $('group');
  let deck;
  let current;

  function selectedGroups() {
    return language.value === 'en' ? data.groups : data.frenchGroups;
  }

  function setOptional(id, text) {
    $(id).textContent = text || '';
    $(id).hidden = !text;
  }

  function showCard() {
    current = deck.next();
    const english = language.value === 'en';
    $('prompt-language').textContent = english ? 'ENGLISH' : 'FRANÇAIS';
    $('prompt-word').textContent = current.prompt;
    $('prompt-word').lang = english ? 'en' : 'fr';
    $('card-reference').textContent = `Word reference: ${current.id.toUpperCase()}`;
    setOptional('prompt-ipa', current.ipa ? `/${current.ipa}/` : '');
    $('answer-label').textContent = english ? 'MEANING' : 'ENGLISH';
    $('answer-word').textContent = english ? current.meaning : current.equivalent;
    $('answer-word').lang = 'en';
    setOptional('meaning-extra', english ? '' : current.meaning);
    setOptional('equivalent', english ? current.equivalent : '');
    $('equivalent-block').hidden = !english || !current.equivalent;
    setOptional('example', current.example);
    $('example').lang = english ? 'en' : 'fr';
    $('example-block').hidden = !current.example;
    setOptional('explanation-fr', english ? '' : current.explanationFr);
    const dictionary = $('dictionary');
    const url = english
      ? `https://www.oxfordlearnersdictionaries.com/search/english/?q=${encodeURIComponent(current.prompt)}`
      : (current.dictionaryUrl || `https://www.larousse.fr/dictionnaires/francais/${encodeURIComponent(current.prompt)}`);
    dictionary.hidden = !url;
    if (url) dictionary.href = url;
    else dictionary.removeAttribute('href');
    $('dictionary-name').textContent = english ? 'Oxford Dictionary' : 'Larousse';
    $('answer').hidden = true;
    $('hint').hidden = false;
    $('reveal').disabled = false;
    $('reveal').setAttribute('aria-expanded', 'false');
  }

  function resetDeck() {
    const english = language.value === 'en';
    const cards = (english ? data.english : data.french).filter(card => card.groupId === group.value);
    const selected = selectedGroups().find(item => item.id === group.value);
    const coverage = selected;
    const notes = [`${cards.length} ${cards.length === 1 ? 'word' : 'words'} available`];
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

  function changeLanguage() {
    const english = language.value === 'en';
    $('group-control').hidden = false;
    $('group-label').textContent = english ? 'ENGLISH GROUP' : 'FRENCH GROUP';
    const groups = selectedGroups();
    group.replaceChildren();
    for (const item of groups.filter(item => item.available)) {
      const option = document.createElement('option');
      option.value = item.id;
      option.textContent = `${item.title} (${item.available})`;
      group.append(option);
    }
    group.disabled = !groups.some(item => item.available);
    group.value = groups.find(item => item.available)?.id || '';
    resetDeck();
  }

  try {
    if (!data || !Array.isArray(data.groups) || !Array.isArray(data.frenchGroups) || !Array.isArray(data.english) || !Array.isArray(data.french) || !data.coverage?.french) {
      throw new Error('The dictionary data is invalid.');
    }
    language.disabled = false;
    $('practice').setAttribute('aria-busy', 'false');
    language.value = 'en';
    changeLanguage();
    $('reveal').addEventListener('click', () => {
      $('answer').hidden = false;
      $('hint').hidden = true;
      $('reveal').setAttribute('aria-expanded', 'true');
      // Keep focus on the reveal control for keyboard and screen-reader users.
    });
    $('next').addEventListener('click', showCard);
    language.addEventListener('change', changeLanguage);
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
