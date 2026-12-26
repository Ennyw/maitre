# Troubleshooting

Problems a first install can hit, what each one looks like, and what to do. If yours isn't here, open
**Settings > Diagnostics** in Maitre first: it checks the AI, your review connection, backups and recent errors in
one place. Still stuck? [Report a bug](https://github.com/Ennyw/maitre/issues/new/choose) and paste what Diagnostics
says (it never includes your keys).

Where things are kept: Maitre stores everything in one data folder, `%USERPROFILE%\.maitre` on Windows
(`~/.maitre` elsewhere). The log is `maitre.log` in that folder.

## Windows won't let me install or open it

**"Windows protected your PC"** (a blue box when you open `Maitre-Setup.exe`).
Maitre isn't code-signed yet, so Windows SmartScreen doesn't recognise it. Click **More info**, then **Run anyway**.

**The browser says the download "isn't commonly downloaded"** or blocks it.
Each new version starts with no download history. Choose **Keep** (in Edge: the three dots next to the download,
then **Keep**). You can check the file against `SHA256SUMS.txt` on the release page.

**"This app has been blocked by your system administrator"**, or there is no Run anyway button.
This is a work PC whose IT policy only allows approved programs. Please don't try to get around it. Ask IT to
approve Maitre and send them the [release page](https://github.com/Ennyw/maitre/releases/latest) and its
`SHA256SUMS.txt`. The portable zip is the same app, so it is blocked by the same policy.

**I downloaded "Source code (zip)" and nothing works.**
That zip is the raw code, which needs Python. Download `Maitre-Setup.exe` or `Maitre-Portable.zip` from the
[latest release](https://github.com/Ennyw/maitre/releases/latest) instead.

## It installed, but I can't see it

**Nothing opened after installing, or it vanished when I closed the window.**
Maitre lives in the system tray by the clock. Click the **^** arrow next to the clock to find the Maitre icon,
then click it to open the window. Closing the window leaves Maitre running so it keeps checking reviews; right-click
the icon and choose **Quit** to stop it.

**Opening it again does nothing.**
Only one copy runs at a time. Opening it again shows the window of the copy that is already running. If no window
appears, open `http://127.0.0.1:8080` in your browser.

**The window is blank, or the browser opens instead of the app window.**
The app window uses Microsoft Edge WebView2, which comes with Windows 10 and 11 but can be missing or switched off
on some PCs. Maitre falls back to your browser, which works just as well. Installing the
[WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) (or asking IT to) brings the app window
back.

**"This site can't be reached" at 127.0.0.1:8080.**
Maitre isn't running, or another program is using port 8080. Start Maitre from the Start menu and wait a few
seconds. If it still fails, look at the last lines of `maitre.log` in the data folder. A line about the address
being in use means another program has the port: close it, or set the `MAITRE_PORT` environment variable to another
number such as `8090`.

## The AI key is rejected

**"The AI isn't connected: its key is missing or not valid."**
Open **Settings > The AI**, paste the key again and press **Save and test the AI**. Common causes:

- Part of the key was missed when copying. Copy it again with the provider's own copy button.
- The key was made for a different provider than the one picked in the list.
- The key was deleted or has expired on the provider's website. Make a new one there.
- The provider needs billing set up before keys work, even for small amounts. Check your account on their site.

**"The AI is busy (free plans have daily limits)."**
Free keys have a daily or per-minute limit. Wait and press **Redraft**, or move to a paid plan with the provider.

**"Can't reach the AI."**
If you use Ollama (an AI on your own PC), check Ollama is running. Otherwise check the internet connection. On a
work network, a firewall may block AI providers: ask IT, and tell them which provider you picked.

## Reviews aren't appearing

**Nothing shows on the dashboard.**
Maitre only shows reviews that have no reply yet. Check which way you're bringing reviews in:

- **Pasted or imported (CSV):** reviews only arrive when you add them. Use **Add reviews** on the dashboard.
- **Google:** press **Check Google now** on the dashboard. If Diagnostics says Google isn't connected, open
  **Settings > Connections > Google** and sign in again. Google has to approve API access for your business first,
  which can take a few days; [docs/google-api-access-application.md](google-api-access-application.md) explains it.
- **Reputation.com:** open **Settings > Connections > Reputation.com** and press the test button. A 401 means the API
  key was not copied in full. If your account is in Europe, pick the EU region.

**Old reviews are missing.**
On the first check Maitre drafts recent unanswered reviews only, and keeps older ones as history for learning your
voice. They aren't lost.

**Reviews stopped arriving after a while.**
Maitre only checks while it is running, so the PC has to be on and logged in. Diagnostics shows when the last check
happened. A Google sign-in can expire if the Google Cloud app is still in "testing": publish it in Google Cloud, then
sign in again.

## Replies aren't being posted

**I approved a reply but it isn't on Google.**
Look for the yellow note at the top of the dashboard: in **Test mode** replies are recorded in Maitre but nothing is
posted, so you can try it safely. When you're ready, switch the **Test / Live** switch in the side bar to **Live**.
If you paste replies into Google yourself, press **I've posted it** after pasting.

**A draft is held with a reason such as "contains a phone number".**
Maitre holds drafts that the review sites' rules forbid, such as personal contact details or offers of free items.
Edit the draft to take it out. Contact details for the venue itself are allowed, except on TripAdvisor.
