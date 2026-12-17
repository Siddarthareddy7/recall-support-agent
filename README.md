# Recall | Customer support with Hindsight

Recall is a Python and Streamlit prototype for a support team. Try a suggested fix, rate it, then open a new chat. A returning customer can get the step that worked the last time. The four supported topics are Wi-Fi, sign-in, payment and app crashes.

## 1. Run the project

Use Python 3.11–3.13. The app runs locally without API keys. Use fictional data only. The demo profile selector does not authenticate users.

On macOS or Linux, from the repository root run

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py --server.port=8502
```

On Windows, open PowerShell in the repository and run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port=8502
```

Open [Recall](http://127.0.0.1:8502) and stop the local server with Ctrl+C. On Windows you can also use `./run.ps1` after installing dependencies.

### Tour the workspace

1. Check the header for **Local mode** or enabled services. Open **Connections** to manage Hindsight and Groq. Use Streamlit’s **Rerun** after a code change to keep your current session. A browser refresh clears session keys.
2. Choose a **Customer profile** in **Support chat**. On a phone, scroll below the conversation for the customer controls. Switching profiles starts a new chat.
3. Choose a topic or type a message. A returning customer can also use **I’m having the same problem again**. Open **Message sentiment → See model scores** to inspect the classifier’s prediction.
4. Rate a suggestion. With memory on, **Customer memory** displays the two latest rated fixes and their local times. Expand **Earlier feedback** for more. An open ticket moves **Review queue** above the saved fixes.
5. In **Analytics**, choose a customer and period to filter the report. The report starts with all customers, independently of the current chat profile.

### Remember a customer across visits

- Under **Device & network**, save a fictional device, OS, network and app version. Ask about Wi-Fi or a crash to see tailored guidance. Blank fields clear old information. These fields stay in local SQLite. They are never added to the model prompts.
- **Save transcripts** is opt-in. Turning it on or off starts a new chat. When enabled, **History** shows subsequent messages, replies, evidence and ratings even after a restart. Choose a saved thread to continue its latest supported topic in a new chat. Prior turns do not replay against either API. Historical messages from before this feature cannot be recovered.
- The sentiment panel shows up to five recent customer labels. Two negative labels in the last three messages about an unresolved topic offer local review. A fix that worked or a closed ticket resets that topic's review window. The customer chooses whether to open the ticket. Existing escalation rules still apply.
- The local database has no encryption or access controls. Basic masking catches some numbers, emails and tokens. Do not enter secrets, identifying details or real customer information. Removing a transcript leaves ratings, tickets, analytics and Hindsight memories in place. Turning memory off pauses profile reads and history writes. Groq explanations have their own independent toggle.

## 2. Try the before-and-after experiment

Use a demo profile with no saved history.

1. Choose **Maya Rao** and leave **Use memory** on. Pick **My Wi-Fi keeps dropping**. The first suggestion is to reconnect.
2. Expand **How did the agent decide?** to see the four similarity scores. Select **Try another fix**. Recall records that reconnecting failed and proposes moving closer to the router.
3. Select **That worked**. Check the two outcomes under **Customer memory**. You can also type “That didn't work” or “It worked”.
4. Choose **New chat**. Enter “Same problem again”. Recall uses the earlier Wi-Fi case and recommends moving closer to the router. Expand **Why this step?** to inspect the evidence.
5. Turn off **Use memory** and send “Same problem again”. There is no saved context available to this chat, so it asks you to identify the issue. Asking about Wi-Fi explicitly starts at step one.
6. Turn memory back on and switch to Arjun Shah. Maya’s history stays with Maya.

New chat clears the conversation on screen. Turning memory off prevents history reads and writes for that chat. Neither operation deletes stored outcomes. Switching profiles or connections starts a new chat.

## 3. Read the code in this order

| File | What to follow |
| --- | --- |
| [app.py](app.py) | Streamlit reruns the script after a click. Session state holds the visible messages, active topic and attempts. |
| [customer_context.py](customer_context.py) | Store device setup and opt-in transcripts, and query recent sentiment within a case. |
| [context_view.py](context_view.py) | Manage setup, saved conversations and cross-chat review signals. |
| [workspace_ui.py](workspace_ui.py) | Format saved fixes, timestamps and feedback for the customer panel. |
| [style.css](style.css) | Style the Streamlit layout. For example, the Python widget key `topic_wifi` becomes the CSS class `.st-key-topic_wifi`. Screen width rules adjust spacing on smaller screens. The logo and welcome illustration come from local SVG files in `assets/`. |
| [agent.py](agent.py) | GUIDES holds example words and three actions per issue. Read similarities(), classify(), answer(), then remember(). |
| [sentiment.py](sentiment.py) | Train a separate supervised text classifier and inspect predictions with analyze(). |
| [sentiment_view.py](sentiment_view.py) | Display the latest tone, class scores, supporting terms and a local practice box. |
| [escalation.py](escalation.py) | Match requests for a human and decide when an unresolved case should enter review. |
| [review_view.py](review_view.py) | Display local tickets for the selected profile and resolve a case. |
| [support_metrics.py](support_metrics.py) | Import older ratings and tickets, then group local events into cases and count outcomes. |
| [support_dashboard.py](support_dashboard.py) | Filter the report, render the charts and export the filtered case list. |
| [memory.py](memory.py) | History.save writes one rating. History.recent uses a customer filter and returns the newest rows first. |
| [services.py](services.py) | Optional HTTP calls save or recall Hindsight records and request an explanation from Groq. |
| [test_recall.py](test_recall.py) | Short reproducible experiments for the decision logic, API adapters and Streamlit UI. |

### What the ML part does

The four topic descriptions form a tiny reference collection. Scikit-learn turns each description into a TF-IDF vector. Words specific to one topic carry more weight. The app transforms a new message with the same vocabulary and takes a dot product against each normalized guide. This gives cosine similarity. A larger score means more matching vocabulary. A score of 0.25 does **not** mean a 25% probability.

The highest positive score picks a guide. With no matching words, the agent asks for clarification unless it recognizes a follow-up. A phrase such as “same problem again” can use the current topic or a recalled case. A successful action moves to the front. Failed actions are skipped. If all three steps fail, the agent recommends human support.

The ML model stays fixed. Feedback changes future decisions through stored evidence. Try adding a fifth topic with distinctive words and three safe actions to GUIDES, then add a test for it. A useful evaluation is to collect paraphrased prompts and count how many reach the intended topic.

### Sentiment analysis walkthrough

In **Message sentiment → Try sentiment analysis**, type an English message and press Enter. This practice box runs on the Streamlit server without making an API call, saving a ticket or changing the conversation. Try these examples from the development machine.

| Input | Predicted tone | Top score |
| --- | --- | --- |
| I'm frustrated because my Wi-Fi keeps dropping | Negative | 86% |
| Can I get an invoice? | Neutral | 86% |
| Thanks, that worked perfectly! | Positive | 96% |
| Will this work? | Unclear | 40% |

1. **Define the task.** We classify the tone of a message. The existing issue classifier separately decides which guide to use. A customer can ask a neutral question about a payment or express frustration about a payment.
2. **Read the labels.** [support_train.csv](examples/support_train.csv) contains 216 fictional examples, 72 per class. Each row has a message (X) and a human-readable class (y). The examples were written for this prototype. No customer history is used in training.
3. **Prepare the text.** normalize() lowercases words, standardizes Wi-Fi and marks negated words. For instance, “isn't helpful” becomes “is not not_helpful”. This allows the model to learn different weights for helpful and not_helpful.
4. **Create features.** The TF-IDF vectorizer learns a vocabulary from training messages. It creates one numeric column per single word or adjacent word pair. Rare terms get more weight than terms common across the collection.
5. **Fit logistic regression.** The pipeline learns a weight for each feature and each of the three classes. Training runs once on first use and is cached in memory. Restart the process after editing the training CSV. The current chat never retrains it.
6. **Predict and explain.** For a new message the model combines each TF-IDF value with its learned weight, adds the class intercept and converts the three totals into scores that sum to one. The supporting terms are the largest positive contributions to the leading class. Scores are estimates, not measurements of emotional intensity. An empty feature vector, a top score below 45%, or a lead below 10 percentage points produces **Unclear**. These cutoffs are demo choices.
7. **Use the result.** A negative score of at least 60% prompts a short acknowledgment. A clearly positive comment without an identified issue can get a thank-you. Only explicit feedback changes the saved fix. Automatic follow-up prompts and button clicks do not get sentiment labels. Normal chat still uses the configured Hindsight and Groq connections. The sentiment classifier itself sends no data to them.
8. **Evaluate.** We used [36 development examples](examples/support_eval.csv) to guide improvements and [30 separate test examples](examples/support_test.csv) to check the final version. On those 30 messages, 23 labels matched, 4 were wrong and 3 were unclear. Counting unclear as a miss gives 76.7%. For example, the model incorrectly called “I've lost patience with your service” positive. Treat the results as a teaching exercise. Real deployment would require representative customer examples and validation across languages and writing styles.

Run the test-set evaluation in PowerShell to see precision, recall, F1, a confusion matrix and all missed messages.

```powershell
python sentiment.py
```

For a short Python exercise, change the sentence in the following example and compare the scores. A higher score for a class means the model favors that label more strongly on that input.

```python
from sentiment import analyze

for message in ["I'm happy now", "I'm not happy"]:
    result = analyze(message)
    print(message, result["label"], result["scores"], result["terms"])
```

### Automatic complaint escalation

In [Recall](http://127.0.0.1:8502), leave **Use memory** on. The **Review queue** shows local demo tickets for the selected profile. No external help desk, email or support staff receives a notification. The demo has no staff login, so anyone using the profile selector can view and resolve its tickets.

1. **Identify the complaint.** The topic matcher selects a guide. A request such as “I want to speak to a human” uses the current topic if available, or General if no topic is known.
2. **Count failed steps.** Each **Try another fix** click or recognized negative rating records one unsuccessful action. SQLite counts distinct actions for this customer and topic since the last success or ticket closure. Opening a new chat preserves this count.
3. **Decide whether to escalate.** A direct request for a human, two different failed actions, or one failed action followed by a new message scoring at least 80% negative triggers review. A first negative message on its own does not trigger the sentiment rule. An automatically generated follow-up has no sentiment score. Running out of guide steps also triggers review.
4. **Pause troubleshooting.** The agent returns a ticket number and a reason. A SQLite uniqueness constraint keeps one open ticket per customer and topic, even if the same request arrives twice. The ticket stores the profile ID, topic, failed steps, reason, available negative score and timestamps. The ticket does not include a transcript or keys.
5. **Resolve the ticket.** Open the ticket under **Review queue** and select **Resolve RC-…**. This moves the ticket to resolved history, resets the failure count for that issue and starts a new chat. It preserves the earlier feedback for reference. With memory off, the agent can suggest human support in the current chat but never reads or creates tickets.

**Try the sentiment trigger.** Use a demo customer with no unresolved Wi-Fi attempts. Choose **My Wi-Fi keeps dropping**, click **Try another fix** once, then type “I'm frustrated because my Wi-Fi keeps dropping”. In the browser test this scored 86% negative and opened a ticket. The score estimates the message class, not how angry the customer is.

**Try the failure trigger.** Choose a new topic, mark two different steps unsuccessful and look for a single ticket. Start a new chat and repeat the issue to see the same ticket ID. The local queue works without Groq or Hindsight.

**Adjust the policy.** In [escalation.py](escalation.py), FAILURE_LIMIT is 2 and NEGATIVE_THRESHOLD is 0.80. These are demonstration choices. Logistic regression supplies the negative score. Python rules make the escalation decision. In real support data, measure missed complaints and unnecessary handoffs before tuning the thresholds.

### Customer support analytics walkthrough

Open **Analytics** next to **Support chat**. The initial report includes all demo customers and all available dates. Selecting a customer here only filters the report. It leaves the active chat profile unchanged. Use the dashboard’s **Refresh** button for changes made in another tab. A full browser refresh clears the API session.

1. **Log an event.** With memory enabled, a customer prompt or typed rating records the profile ID, recognized topic, predicted label and UTC timestamp in SQLite. The analytics log excludes message text, API keys, practice input, generated replies and automatic follow-up messages. Feedback buttons count as ratings, never as sentiment. Turning off memory hides the report and stops logging that chat.
2. **Use existing history.** On first launch the app imports previous feedback and ticket events once. Older complaint dates use the earliest saved rating or ticket as a proxy for the first contact. Historical sentiment is unavailable. SQLite triggers log new ratings, ticket openings and closures in the same transaction as the underlying change.
3. **Group attempts into cases.** In summarize(), the active case is indexed by customer and topic. The case begins on the first recognized topic, rating or ticket. Further attempts for the same unresolved issue belong to that case even in a new chat. A successful rating or resolved ticket closes the case. Another complaint on that topic then starts a new case. Unclassified messages count towards tone only.
4. **Choose a period.** Today, Last 7 days and Last 30 days include today in India Standard Time. The report groups complete histories before filtering by case opening date. It shows current outcomes for those cases. Sentiment uses the date of each message, so a follow-up today can contribute to today's sentiment even if the case opened yesterday.
5. **Read the charts.** Case bars split topics by current status. The sentiment chart shows the four model labels. Volume is hourly for today and daily over longer periods. The table lists each case once and **Download filtered cases** exports those rows as CSV. Open tickets are handled in Support chat under Review queue.

| Metric | Calculation |
| --- | --- |
| Cases | Count of cases opened in the selected period |
| Resolution rate | (Cases with a successful fix + cases closed in review) ÷ cases |
| Escalation rate | Cases ever given a ticket ÷ cases |
| Awaiting review | Cases with a ticket still open |
| Sentiment share | Messages with the label ÷ all labeled messages, including Unclear |

A resolved ticket counts towards both resolution and escalation. The two percentages need not add to 100%. When the denominator is zero, the report displays a dash.

**Try a controlled example.** In a profile with no pending sign-in issue, choose “I can’t sign in”, mark one step unsuccessful and type “It worked!” for the next. You should see one more resolved case, two ratings and two sentiment labels. Switch the report filter to a different customer to verify that the case disappears.

## 4. Connect Hindsight and Groq

**Local mode** works without credentials. It uses scikit-learn, fixed troubleshooting steps and SQLite. To demonstrate live memory, connect Hindsight, save a fix, start a new chat and inspect the returned evidence.

1. Sign in to [Hindsight Cloud](https://ui.hindsight.ai/). In a demo organization choose **Organization → API Keys → Create API Key**. Name it Recall, choose an expiration and select **Create**. Copy it immediately. See the [key guide](https://docs.hindsight.ai/cloud/api-keys/). For restricted keys, grant access to the demo banks you plan to use, such as recall-demo-priya.
2. In [Groq Console](https://console.groq.com/keys) choose the demo project, click **Create API Key** and copy the new key. See the [Groq quickstart](https://console.groq.com/docs/quickstart).
3. In Recall, choose your demo customer and open **Connections**. Paste the keys into their corresponding masked fields and press **Check & connect**. You can submit one key at a time. The app checks the selected bank configuration and Groq’s available models. Each successful check enables that service. The fields clear when submitted. The session keys are forgotten on page refresh or **Clear session keys**.
4. Keep **Use memory** on and try a fresh demo profile. Repeat the Wi-Fi experiment. Earlier local feedback is not uploaded automatically. Live requests may use provider credits.
5. Confirm **Saved to Hindsight and SQLite** after rating a fix, then **Why this step? · Hindsight** in the next chat. If the label says **SQLite fallback**, the live recall is unverified. Check the API URL, credentials, bank access and indexing status.


### Verify Hindsight directly

With **Use memory** and **Hindsight** enabled, open **Connections → Verify live memory**. Each click stores one fictional sign-in fix with a new verification tag in the selected bank. The check uses a fresh Hindsight client to recall the exact tag, fix and outcome. It bypasses SQLite and Groq and leaves the test record in the bank. Normal support suggestions ignore this tag. If the result is delayed, use **Retry retrieval only** to avoid another write. This checks the cloud adapter. Use step 5 above to verify the separate customer chat workflow.

### Connection troubleshooting

- **Hindsight 401.** Reconnect with an active key for the demo organization. Enter it only in the masked field.

- **Hindsight 403.** Read the hint shown in Connections. If the key is scoped, check that it permits the exact bank shown above the form. For Priya this is `recall-demo-priya`. If needed, create that bank in the Hindsight Cloud organization and grant the demo key access to it. No organization-wide access is required for an existing bank. A missing bank can show as pending until the first successful save.
- **Groq 404.** The app now asks for the [active models](https://console.groq.com/docs/models) and prefers `openai/gpt-oss-20b` by default. If none of the supported chat models is available, check the model permissions of the Groq project that owns the key.
- **Both services.** A successful read check does not guarantee writes or generation. Test with a fictional question, rate a fix and verify its source in a new chat.

**Alternative setup for developers.** The form uses the standard cloud endpoints. For a [self-hosted Hindsight server](https://hindsight.ai/oss/developer/api/quickstart) or credentials supplied before launch, use environment variables from [.env.example](.env.example) and enable the toggles. HINDSIGHT_API_URL defaults to https://api.hindsight.ai with a cloud key. For a local server use http://127.0.0.1:8888 if applicable. Prefer session keys if your directory syncs to cloud storage. Never commit credentials or share them in chat.

Hindsight receives the query at recall time, and a description of the chosen step and outcome at save time. Each profile has a distinct bank such as `recall-demo-maya`. The agent uses returned metadata to select a known action. Groq receives the selected topic, action, explanation context and any supporting evidence to explain why the action might help. The local decision still works if either service fails.

## 5. Verify changes

```powershell
python -m unittest -v
```

Run tests from an activated virtual environment. Tests use temporary databases and simulated API responses. For a real cloud check, follow step 4. The app stores local profiles, optional transcripts, sentiment labels, tickets, rated topics, suggested steps, outcomes and timestamps in data/support.sqlite3. Use fictional data only. Profiles are a demo selector with no authentication. This is a local teaching app, unsuitable for public deployment with real customer information.
