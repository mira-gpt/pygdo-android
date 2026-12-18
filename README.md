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

`android.apk.html` shows phone installation instructions and links to the
published pilot APK. To make a build available, verify its signature, then place
it as `secret_android_download/Mira-<version>-debug.apk` under the instance's
configured files directory. The download serves the highest version staged
there. The old unversioned filename is a fallback if no versioned APK is
present. Serve this directory only through the APK method; the normal
file server does not expose it. The download requires HTTPS and does not issue
or contain a device token.

From the PyGDO root, an operator initializes the private mailbox and approves an
expiring device grant for an existing Android member (replace `USER_ID` with
that member's numeric ID). The app's **Pair device** button generates a random
token and shows its SHA-256 fingerprint, not the token:

```sh
python3 -m gdo.android.store protected/android-mailbox.sqlite3 init
python3 -m gdo.android.store protected/android-mailbox.sqlite3 approve USER_ID FINGERPRINT
python3 -m gdo.android.store protected/android-mailbox.sqlite3 revoke DEVICE_ID
```

Run these commands as the service account and verify the pilot's identity
before approving a fingerprint. Existing pilot apps that still expect a
manually issued token can use the operator-only `issue USER_ID` command.
The web and Dog processes must share that database with private write
access to its directory; never make it publicly readable. Grants expire after
seven days; approving again renews a fingerprint for the same account only,
unless revoked. Tokens are stored on the server only as digests.

From app version 0.9, **Connect device** or the first message registers via
`POST /android.signup.html` over HTTPS. This creates a fresh Android member
with an alphanumeric account name and uses the same account/password setup as
TCP sign-up. The app creates its own secret, with no shared registration
password. Registrations are rate-limited per network address and globally.
The device token remains valid until revoked, and repeating registration with
the same active token returns the same account. Initialize the private mailbox
before enabling the connector; web and Dog both need access to it.

From 0.14, **Settings** supports two HTTPS signup modes. Bearer enrollment
may propose an unused random name via X-Android-Name (android + 24 hex digits).
HTTP Basic with UTF-8 credentials signs in to the Android connector or creates
a new member for an unused custom name. The password must be 8–72 bytes.
Success returns the username and a fresh device token for subsequent Bearer
requests. Web account linking is separate. Never log Authorization headers.

- `POST /android.mailbox.html`: form fields `request_id` (32 lowercase hex
  characters) and `text`; a new request gets HTTP 202 and a JSON status. Repeat
  the same request ID and text to check status without dispatching twice.
- `GET /android.mailbox.html?request_id=…`: returns status and, when done,
  the reply. Both methods require `Authorization: Bearer …` over HTTPS. The
  server takes the account and device from the token, never from supplied IDs.
- Dog receives a server-generated dispatch ID through IPC, hands the text to
  the local agent, and accepts `$android.reply <dispatch-id> <text>` only from
  an owner on TCP. Mailbox text is not executed as a Dog command. Requests time out after
  three minutes; records older than a day aren't returned and are pruned on
  the next new request. Use a private agent terminal, not one shown on a stream.
  An isolated end-to-end live Dog test is still needed before enabling the
  pilot on Mogwai.

### Android as a Dog connector

Installing the module registers and seeds the `android` connector server
with `.` as its default command prefix.
Provision an Android connector member with the chosen account name and use
that member's ID when approving the device. No IMEI or phone number is
used. `.displayname <name>` changes the Android account's own display name,
without changing a linked main account. Other accounts' usernames and display
names are reserved across the instance. The Android app's GDO server setting selects the instance for both the
bridge and the audio-only HLS player.

`POST /android.bridge.html` accepts the same authenticated request format as
the mailbox. Plain text goes to Mira as a private `$chat` envelope:
`--reply-to` is the Android account ID, `--reply-request` identifies the
specific device request, and `--user-name` is the linked display name (or the
Android display name if unlinked). Reply with
`$say.to <user_id> --prefix=0 --reply-request=<id> "<message>"` from the
authenticated owner TCP client. Replies never fan out to another device or
connector.
Commands use normal Dog
dispatch with the verified Android sender and ordinary connector permissions.
Only a server-generated dispatch ID goes through `android.bridge_ipc`.
`GET /android.bridge.html?request_id=…` reads the response for that device.
Bridge requests do not appear in the public incoming chat event.

On the web, run `user.connect` from the account that will be the master and
select the Android connector account. The web form displays the code and
`.user.approve <code>` with the default prefix. Submit that command from the authenticated Android
account. An Android display name, its device token, and the approval code
serve different purposes.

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
