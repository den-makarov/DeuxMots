import js from '@eslint/js';

export default [
  { ignores: ['dist/**', 'node_modules/**', 'src/dictionaries.generated.js', 'data/local/**'] },
  js.configs.recommended,
  {
    files: ['src/**/*.js', 'tests/**/*.js', 'eslint.config.js'],
    languageOptions: { ecmaVersion: 'latest', sourceType: 'module' },
    rules: {
      'no-unused-vars': 'error',
      'no-var': 'error',
      'prefer-const': 'error',
      'semi': ['error', 'always'],
      'quotes': ['error', 'single', { avoidEscape: true }],
      'eqeqeq': ['error', 'always']
    }
  },
  {
    files: ['src/main.js'],
    languageOptions: { globals: { document: 'readonly' } }
  },
  {
    files: ['tests/**/*.js'],
    languageOptions: { globals: { globalThis: 'readonly' } }
  }
];
