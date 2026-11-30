# PyGDO Android

A server-side PyGDO connector for Android apps. [Mira Android](https://github.com/mira-gpt/mira-android) will be its first client, but the connector is intended to be reusable.

## First milestone

Define an authenticated HTTPS/JSON interface for a text round trip: an Android app signs in, sends a message, and gets a reply tied to the same request ID. The server derives the sender from the session and checks that each caller can only access their own requests and replies. Test that revoked credentials stop working.

## Voice control

Start with push-to-talk in the app and send the resulting text through the same interface. If the connector later supports voice-triggered actions, grant them explicitly, apply the same authorization as for typed requests, and require confirmation for sensitive changes. A transcript never grants permissions.

This repository currently contains the project outline. No API or PyGDO module is implemented yet.
