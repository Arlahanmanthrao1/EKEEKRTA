# Zoom and Google Meet scheduling

[Recruit CRM scheduling](https://help.recruitcrm.io/en/articles/15587174-scheduling-meetings-in-recruit-crm-new-ui) and its [Zoom integration guide](https://help.recruitcrm.io/en/articles/9546360-generating-zoom-link-while-setting-up-meetings-in-recruit-crm) document connecting a provider account, generating links while scheduling, and launching those links from the portal.

Training institution administrators connect their institution’s Google or Zoom account under **Integrations → Meeting platforms**. Trainers select an institution-connected provider when scheduling a batch class. University faculty connect their own accounts from their faculty dashboard. Pick a connected provider when scheduling a course or batch class. Learners open the generated link from their calendar or batch page. Meetings are created under the connected provider account. When a trainer needs to host, arrange the host or co-host permissions supported by that provider. Disconnect removes the stored connection from Ekeekrta. You can also revoke access in the provider's account settings.

Ekeekrta stores the schedule and shares the participant link with the authorized roster. Google Meet and Zoom open in a new tab. Ekeekrta Meet keeps its own in-app classroom workflow. The provider integration does not send calendar invitations, cancel meetings at the provider, or import provider attendance. Cancelling in Ekeekrta removes the join link from its calendar. Google uses the Meet Spaces API, so no event is added to the host's Google Calendar.

## Configure the backend

Use separate server-side credentials for meeting authorization. Do not expose any client secret as a frontend variable.

- **Google Meet.** Enable the Google Meet REST API in Google Cloud. Create a Web OAuth client and authorize the backend callback at `/integrations/meetings/google_meet/callback`. The consent flow requests `openid`, `email` and `https://www.googleapis.com/auth/meetings.space.created`. Add the host account as a test user if the app is in testing. Set `MEETING_GOOGLE_CLIENT_ID`, `MEETING_GOOGLE_CLIENT_SECRET` and `MEETING_GOOGLE_REDIRECT_URI`. [Google Meet spaces.create](https://developers.google.com/workspace/meet/api/reference/rest/v2/spaces/create)
- **Zoom.** Create a user-managed General App for server-side OAuth in Zoom Marketplace. Authorize the HTTPS backend callback at `/integrations/meetings/zoom/callback` and add it to the OAuth allow list. Add `meeting:write:meeting` and `user:read:user`. Set `MEETING_ZOOM_CLIENT_ID`, `MEETING_ZOOM_CLIENT_SECRET` and `MEETING_ZOOM_REDIRECT_URI`. [Zoom OAuth](https://developers.zoom.us/docs/integrations/oauth/) · [Zoom granular scopes](https://developers.zoom.us/docs/integrations/oauth-scopes-granular/)

For the production backend, the full callbacks begin with `https://smart-virtual-lms-backend-gules.vercel.app`. The frontend origin must be permitted by `ALLOWED_ORIGINS` or the institution portal configuration. For local Google testing use the exact loopback URL from the example environment file. A confidential Zoom app uses an HTTPS callback.

## Live acceptance check

1. Sign in as the training institution administrator or university faculty and connect each provider. Confirm the linked email.
2. Schedule a meeting for an existing course or batch and check the date and provider on the schedule.
3. Sign in as an enrolled learner and open the provider link. Check that a learner from another batch cannot see it.
4. Disconnect the account and confirm that new classes require reconnecting while existing scheduled links remain available.


## Record training batch classes

The institution administrator connects Google Meet or Zoom under **Integrations**. Use the same provider account email as the trainer’s connected Google Drive email for classes that will be recorded. Each service requires its own authorization. Enable the Google Meet API and add `https://www.googleapis.com/auth/meetings.space.settings` to **Google Auth Platform → Data Access** for the Meet OAuth project. Reconnect existing Google Meet accounts to grant the additional scope.

In the batch, select Google Meet or Zoom and check **Record and save to Google Drive**. Select a batch Drive folder before scheduling a Zoom recording. Google Meet requires an eligible organizer account and recording permission. The organizer’s Drive receives the MP4 in **My Drive → Meet Recordings**. Zoom requires an eligible licensed host with cloud recording enabled. When Zoom finishes processing, download the MP4 and use **Upload recording to Drive** on the scheduled class. The Google Picker uploads directly to the batch folder.

Use **Choose recording from My Drive** to attach an existing video, then confirm sharing. Learners can watch it under **Learning → Recorded Classes**. Attaching the recording closes the external class in the batch schedule without adding attendance records or changing attendance percentages.

- [Google Meet space recording settings](https://developers.google.com/workspace/meet/api/reference/rest/v2/spaces#RecordingConfig)
- [Zoom Meetings API](https://developers.zoom.us/docs/api/meetings/)
