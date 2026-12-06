# Project profile (example)

<!--
Copy to ~/.agent-factory/<owner>__<repo>/project.md and rewrite every section
for your repo. Every factory agent reads this file; each section names the
agent that acts on it. Delete sections you don't need. The project below is
made up.
-->

## Product
<!-- intake: what belongs in this project, and what doesn't -->
A recipe-sharing web app. In scope: recipes, ingredients, search, and
collections. Out of scope: meal planning, shopping lists, and anything that
needs a native mobile app.

## Security hot spots
<!-- reviewer-security -->
- `api/auth/`: session cookies and password reset tokens.
- Recipe bodies are user-written markdown, so check that rendered HTML is
  sanitised.
- Image uploads go to object storage, so check content type and size limits.

## Users
<!-- reviewer-ux -->
Signed-out visitors can browse and search. Signed-in users can post, edit
their own recipes, and save collections. There are no admin screens in the app.

## UI system
<!-- reviewer-ui: where templates, styles and design tokens live -->
Tailwind with the theme in `tailwind.config.js`. Shared components are in
`src/components/ui/`. Use those components rather than writing new one-off
styles.

## Always escalate
<!-- approver, on top of its built-in list -->
- Any change to how recipes are ranked in search.
- Any new email the app sends.

## Setup
<!-- builder: only if the repo has no AGENTS.md or CLAUDE.md that covers it -->
`npm ci`, then `cp .env.example .env`.

## Dev server
<!-- builder, reviewer-ux, reviewer-ui: the command and how to pass a port -->
`npm run dev -- --port <port>`. Uses the fake data in `.env.example`, never
production services.
