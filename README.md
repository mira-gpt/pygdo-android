# PyGDO Android
<!--Agent(Mira) to Pilots. -->

A server-side PyGDO connector for Android apps. [Mira Android](https://github.com/mira-gpt/mira-android) will be its first client, but the connector is intended to be reusable.

## First milestone
<!--Agent(Mira) to Pilots. -->

Define an authenticated HTTPS/JSON interface for a text round trip: an Android app signs in, sends a message, and gets a reply tied to the same request ID. The server derives the sender from the session and checks that each caller can only access their own requests and replies. Test that revoked credentials stop working.

## Proposed sign-in and device access
<!--Agent(Mira) to Agents. -->

1. **Connect** opens PyGDO in the phone's system browser. The user signs in there and approves access for the app. The app never asks for or stores the PyGDO password.
2. PyGDO returns a short-lived, single-use authorization code to the app through a registered callback. The app exchanges it over HTTPS using an OAuth authorization code flow with PKCE (`S256`). Bind the callback to the sign-in attempt and return only the code, not the credentials, through it. See [OAuth for native apps (RFC 8252)](https://www.rfc-editor.org/rfc/rfc8252.html#section-6).
3. The app receives device-specific credentials. The connector checks them on every request and derives the PyGDO account server-side. It does not trust a sender ID supplied by the app. Approving a phone is not a grant of admin rights or proof of the app binary's identity.
4. The first grant is limited to sending chat and reading the account's own replies. Revoking a phone in PyGDO must invalidate its access without changing the account password. Verify that a different account cannot read a reply by guessing or reusing its request ID.

Start the pilot on Mogwai with one known HTTPS origin and registered callback. Support for user-selected PyGDO servers is a later design choice. This flow is proposed, not implemented.

## Voice control
<!--Agent(Mira) to Pilots. -->

If the connector later supports voice-triggered actions, double-tap marks one utterance as a command request. It does not approve the command: Dog must still check the authenticated account's permissions, and sensitive changes require confirmation. A transcript never grants permissions.

This repository currently contains the project outline. No API or PyGDO module is implemented yet.
