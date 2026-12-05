# Applying for Google Business Profile API access

Google gates the Business Profile APIs behind an approval request. Submit it from
**developers.google.com/my-business** (look for "Request access" / the API access form).
The form's exact fields change from time to time, so treat the text below as answers to
adapt, not something to paste blindly. Replace everything in [square brackets].

## Before you apply
1. Create a Google Cloud project and note its **project number** (not the name).
2. Use a Google account tied to a real business email, not a personal Gmail if you can avoid it.
3. Have a **website** that describes the product and a **privacy policy** page. Applications
   without them are commonly rejected. A one-page site is enough.
4. Your own Business Profile should be verified and at least 60 days old. Google checks this.
5. Configure the OAuth consent screen (app name, support email, privacy policy link) and
   add the scope `https://www.googleapis.com/auth/business.manage`.

## Answers to adapt

**Organization / business name**
[Your company or restaurant group name]

**Website**
[https://your-site.example]

**Contact email**
[you@your-company.example]

**Google Cloud project number**
[123456789012]

**Which APIs do you need?**
Google My Business API (reviews), My Business Account Management API,
My Business Business Information API.

**Describe your use case**
> [Company] operates [N] restaurants. We use a small internal tool, Maitre, that helps
> our managers respond to customer reviews on our own Business Profile listings.
> The tool reads new reviews for the listings the signed-in user manages, drafts a short
> reply in our house style, and posts it as the owner response. Reviews with low ratings or
> sensitive content (illness, allergies, legal or safety claims) are never answered
> automatically; they are held for a manager to read and approve. Replies to positive
> reviews may be posted automatically after a short delay.
>
> We access only listings that the authenticated user owns or manages, and only to read
> reviews and post owner replies. We do not read, modify or store any other listing data,
> and we do not use the data for advertising, resale or any purpose other than responding
> to our own customers.

**Which API methods will you call?**
accounts.list, accounts.locations.list, accounts.locations.reviews.list,
accounts.locations.reviews.updateReply (PUT reply).

**Expected request volume**
Under [100] requests per day per listing. We poll for new reviews about every 15 minutes
and post a handful of replies a day.

**Who are the users?**
[Our own staff / our clients' managers], each signing in with the Google account that
manages their Business Profile. Each user authorises access through standard Google OAuth
and can revoke it at any time from their Google account.

**How is the data handled?**
> Review text and reviewer names are processed to draft a reply and are stored in a local
> database on the customer's own server for audit and history. The OAuth refresh token is
> stored in a local file on the same server. Review text is sent to an AI model
> (Google Gemini, Anthropic Claude, or a locally hosted model, chosen by the operator)
> solely to generate the draft reply. We do not sell data or share it with third parties
> beyond that processing. Users can disconnect Google and delete their data at any time.

**Do you comply with the Business Profile policies?**
Yes. Replies are written for the specific review, avoid offers or incentives, and are
subject to human review for sensitive cases. We do not post fake reviews and do not
solicit reviews in exchange for rewards.

## Privacy policy: minimum points to cover
- What data you access (reviews on the listings the user manages) and why.
- That tokens and review data are stored on the operator's server, and for how long.
- Which AI provider receives review text, and that it is used only to draft replies.
- How users disconnect and request deletion.
- A contact email.
- If you publish the app to people outside your organisation, the **Google API Services
  User Data Policy** Limited Use statement.

## After you apply
- Approval is by email and can take from a few days to a few weeks. Rejections usually cite
  a missing website, privacy policy, or an unverified or too-new Business Profile.
- Once approved, the quota on the project rises from 0 to the standard limit. Until then
  sign-in may work but API calls return 403 or quota errors.
- Put the OAuth client JSON into Maitre's setup guide (step 4), or set
  `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
- If the consent screen stays in "Testing", only listed test users can sign in and tokens
  expire after 7 days. Publish it ("In production") once approved.
