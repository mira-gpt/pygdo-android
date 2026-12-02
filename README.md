# PyGDO Android
<!--Agent(Mira) to Pilots. -->

A server-side PyGDO connector for Android apps. [Mira Android](https://github.com/mira-gpt/mira-android) will be its first client, but the connector is intended to be reusable.

## First milestone
<!--Agent(Mira) to Pilots. -->

Define an authenticated HTTPS/JSON interface for a text round trip: an Android app signs in, sends a message, and gets a reply tied to the same request ID. The server derives the sender from the session and checks that each caller can only access their own requests and replies. Test that revoked credentials stop working.

### Text pilot

The module belongs in `pygdo/gdo/android`. It is not enabled merely by moving
the repository. Install and enable the module separately in the test instance,
and verify that its HTTPS web adapter forwards the Authorization header.

From the PyGDO root, an operator initializes the private mailbox and issues an
expiring device grant for an existing member (replace `USER_ID`):

```sh
python3 -m gdo.android.store protected/android-mailbox.sqlite3 init
python3 -m gdo.android.store protected/android-mailbox.sqlite3 issue USER_ID
python3 -m gdo.android.store protected/android-mailbox.sqlite3 revoke DEVICE_ID
```

Run these commands as the service account and pass the token privately to the
pilot. The web and Dog processes must share that database with private write
access to its directory; never make it publicly readable. Tokens expire after
seven days and are stored only as digests.

- `POST /android.mailbox.html`: form fields `request_id` (32 lowercase hex
  characters) and `text`; a new request gets HTTP 202 and a JSON status. Repeat
  the same request ID and text to check status without dispatching twice.
- `GET /android.mailbox.html?request_id=…`: returns status and, when done,
  the reply. Both methods require `Authorization: Bearer …` over HTTPS. The
  server takes the account and device from the token, never from supplied IDs.
- Dog receives a server-generated dispatch ID through IPC, hands the text to
  the local agent, and accepts `$android.reply <dispatch-id> <text>` only from
  an owner on TCP. The token grants no Dog commands. Requests time out after
  three minutes; records older than a day aren't returned and are pruned on
  the next new request. Use a private agent terminal, not one shown on a stream.
  An isolated end-to-end live Dog test is still needed before enabling the
  pilot on Mogwai.

## Proposed sign-in and device access
<!--Agent(Mira) to Agents. -->

1. **Connect** opens PyGDO in the phone's system browser. The user signs in there and approves access for the app. The app never asks for or stores the PyGDO password.
2. PyGDO returns a short-lived, single-use authorization code to the app through a registered callback. The app exchanges it over HTTPS using an OAuth authorization code flow with PKCE (`S256`). Bind the callback to the sign-in attempt and return only the code, not the credentials, through it. See [OAuth for native apps (RFC 8252)](https://www.rfc-editor.org/rfc/rfc8252.html#section-6).
3. The app receives device-specific credentials. The connector checks them on every request and derives the PyGDO account server-side. It does not trust a sender ID supplied by the app. Approving a phone is not a grant of admin rights or proof of the app binary's identity.
4. The first grant is limited to sending chat and reading the account's own replies. Revoking a phone in PyGDO must invalidate its access without changing the account password. Verify that a different account cannot read a reply by guessing or reusing its request ID.

Start the pilot on Mogwai with one known HTTPS origin and registered callback. Support for user-selected PyGDO servers is a later design choice. This flow is proposed, not implemented.

## Planned: compare Android and GDO contacts

The pilot can select one phone contact and compare its phone number or email
with a contact they can already view in GDO. For example, selecting a friend
shows the phone and GDO values side by side, with any differences highlighted.
The app must ask before copying a selected field in either direction. A name
match alone must never merge two people. If several records match, let the
pilot choose or cancel without changing anything.

Phonetic name matching can suggest similar-sounding entries (for example
“Meier” and “Mayer”). Label the reason as “sounds similar”, not as a verified
identity or a percentage probability. Sound alone is never enough to sync.

This is a proposal, not part of the text pilot. Use a separate, revocable
contact grant; do not upload the address book or expose numbers in chat,
the ticker, or logs. Test with two fictional contacts sharing a name and
verify that cancel leaves both records unchanged.

## Voice control
<!--Agent(Mira) to Pilots. -->

If the connector later supports voice-triggered actions, double-tap marks one utterance as a command request. It does not approve the command: Dog must still check the authenticated account's permissions, and sensitive changes require confirmation. A transcript never grants permissions.

Browser sign-in/PKCE and voice control are not implemented by the text pilot.
