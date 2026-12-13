import { vocabulary } from './vocabulary.js';
import { validateVocabulary, createDeck } from './deck.js';

const $ = id => document.getElementById(id);
const direction = $('direction');
const reveal = $('reveal');
const next = $('next');
let deck;
let current;

function showCard() {
  current = deck.next();
  const englishFirst = direction.value === 'en-fr';
  const prompt = englishFirst ? 'en' : 'fr';
  const answer = englishFirst ? 'fr' : 'en';
  $('prompt-language').textContent = englishFirst ? 'ENGLISH' : 'FRANÇAIS';
  $('answer-language').textContent = englishFirst ? 'FRENCH' : 'ENGLISH';
  $('prompt-word').textContent = current[prompt];
  $('prompt-word').lang = prompt;
  $('prompt-ipa').textContent = `/${current[`${prompt}Ipa`]}/`;
  $('answer-word').textContent = current[answer];
  $('answer-word').lang = answer;
  $('answer-ipa').textContent = `/${current[`${answer}Ipa`]}/`;
  const dictionary = $('dictionary');
  dictionary.hidden = !englishFirst && !current.laroussePath;
  dictionary.href = englishFirst
    ? `https://www.oxfordlearnersdictionaries.com/search/english/?q=${encodeURIComponent(current.en)}`
    : `https://www.larousse.fr/dictionnaires/francais/${current.laroussePath}`;
  $('dictionary-name').textContent = englishFirst ? 'Oxford Dictionary' : 'Larousse';
  $('answer').hidden = true;
  $('hint').hidden = false;
  reveal.disabled = false;
}

try {
  deck = createDeck(validateVocabulary(vocabulary));
  showCard();
  reveal.addEventListener('click', () => {
    $('answer').hidden = false;
    $('hint').hidden = true;
    reveal.disabled = true;
  });
  next.addEventListener('click', showCard);
  direction.addEventListener('change', () => { deck.reset(); showCard(); });
} catch (error) {
  $('error').textContent = `We couldn’t load the flashcards. ${error.message}`;
  $('error').hidden = false;
  $('flashcard').hidden = true;
  reveal.disabled = true;
  next.disabled = true;
  direction.disabled = true;
}
