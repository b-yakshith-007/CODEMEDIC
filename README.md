# CodeMedic AI
    pip install -r requirements.txt
    python app.py          # open http://127.0.0.1:5000/CodeMedic-AI
    python test_app.py     # run the project tests
AI repair needs the ANTHROPIC_API_KEY environment variable (paid API). MODEL changes the model.
The app executes the code you paste with your user's permissions. Run only trusted code, review every
AI fix, and never host it publicly.

## Local API protections
The server accepts loopback clients only, rejects unexpected Host headers, and checks the Origin on
browser API requests when present. In-memory per-client throttles limit project analysis to 6 requests
per minute, AI and code execution routes to 12 per minute, and other API routes to 60 per minute.
Counters reset when the process restarts and are not shared across multiple worker processes. These
checks reduce accidental or browser-based misuse; they are not authentication or a code sandbox.
Keep the app local and do not expose it to a network.

## Project analysis
Upload a ZIP (8 MB max) or a public GitHub link. Uploaded code is read, never executed.
With an API key, code is sent to the Claude API. Do not upload private or secret data.
Voice input needs a browser with speech recognition (for example Chrome) and microphone permission.
