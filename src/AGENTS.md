# Browser and page assets

Follow the [root guide](../AGENTS.md). Apply these rules to the root HTML
and CSS and the About template too.

- Keep plain ES modules, two-space indentation, single quotes, semicolons,
  strict equality and `const` unless reassigned. See [ESLint](../eslint.config.js).
- Select static or API data in `main.js`. Keep deck rules in `deck.js` free
  of DOM and fetch calls. Pass the document and provider into `mountApp`
  in `app.js`. Put same-origin requests, timeouts and release IDs in
  `provider.js`. Never mix releases or silently fall back to another deck.
- Render vocabulary as text. Validate dictionary destinations before linking.
  Use native controls with visible focus and meaningful disabled states.
  Keep prompts and answers synchronized through group changes and retries.
- Check both languages, keyboard reveal/next, narrow layouts and a failed
  load. For async changes test a late response after switching groups.
  Edit `scripts/about.template.html` for About and rebuild.
