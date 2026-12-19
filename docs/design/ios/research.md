# Context Hub for iPhone: research

Staff product designer, 19 Dec 2026. Research for the design in `spec.md`; the reasons behind
each choice are in `decisions.md`. No code this round.

How this was read. Apple's Human Interface Guidelines pages were read as Apple serves them to its
own site (`https://developer.apple.com/tutorials/data/design/human-interface-guidelines/<page>.json`),
so quotes are Apple's words. WWDC26 session quotes came through a summariser, so treat their wording
as close, not exact. Numbers Apple does not publish are marked "not from Apple". Mobbin was searched
four times; only patterns were taken, never a screen, wording or brand.

Short names below: **HIG/x** = `https://developer.apple.com/design/human-interface-guidelines/x`,
**DOC/x** = `https://developer.apple.com/documentation/x`.

## 1. Liquid Glass: the rules that shape this app

| Rule (Apple's words where quoted) | Source | What it means here |
|---|---|---|
| Liquid Glass is "a distinct functional layer for controls and navigation elements… that floats above the content layer" | HIG/materials | Glass is for the tab bar, the bar buttons, the composer, the answer tray, sheets. Nothing else. |
| "Don't use Liquid Glass in the content layer" | HIG/materials | Chat text, lists, cards, diffs, plans are solid surfaces. |
| "Use Liquid Glass effects sparingly" | HIG/materials | One glass group at the top, one at the bottom of a screen. |
| No glass on glass | HIG/materials | A button inside a tray or a sheet is a solid fill, not a second glass layer. |
| Regular vs clear: clear only over rich media, with a 35% dimming layer | HIG/materials | Regular everywhere. Clear is used nowhere: the app has no media backgrounds. |
| "Apply color to the background rather than to symbols or text"; "Refrain from adding color to the background of multiple controls" | HIG/color, HIG/materials | Exactly one tinted glass control per screen: New session (+). Everything else is untinted. |
| Scroll edge effect: automatic, one per view, not decoration | HIG/scroll-views, DOC/swiftui/view/scrolledgeeffectstyle(_:for:) | Content fades under the bars; we draw no hairlines or bar backgrounds of our own. |
| Concentric shapes | HIG/layout, `ConcentricRectangle` | Sheet and tray corners follow the display corner (62 pt on a 402×874 screen; not from Apple, see section 6). |
| Reduce Transparency makes materials opaque; Increase Contrast adds a border | HIG/accessibility | Every glass surface has an opaque fallback in the spec. |

SwiftUI names (iOS 26.0 unless noted): `glassEffect`, `GlassEffectContainer`, `glassEffectID`,
`.buttonStyle(.glass)` / `.glassProminent`, `backgroundExtensionEffect`, `tabBarMinimizeBehavior`,
`tabViewBottomAccessory` (the `isEnabled:` variant is 26.1), `scrollEdgeEffectStyle`, `ToolbarSpacer`,
`Tab(role: .search)` (18.0).

## 2. What is new in iOS 27 compared with iOS 26

| iOS 27 | Effect on the design |
|---|---|
| `UIDesignRequiresCompatibility` is ignored: no opt-out from Liquid Glass | The app is glass-native from day one; there is no "classic" look to fall back on. |
| Glass was retuned: it "more effectively diffuses complex content", has "a darkened edge along with brighter specular highlights", and "a uniform toolbar appears across the top" when content scrolls under bars (WWDC26, session 102) | Mock-ups draw a darker rim and a brighter top highlight than iOS 26 glass. Bars sit over a soft uniform band, so chat text never shows sharp through a bar. |
| A Liquid Glass slider in Settings › Appearance (clear ↔ tinted), replacing 26.1's two-way choice; Reduce Transparency and Increase Contrast override it | We never set glass opacity ourselves. The design must read at both ends of the slider: all text on glass is ink colour at full strength. |
| `GeometryProxy.concentricCornerRadii` | Trays and sheets get their corner radii from the container, not from constants. |
| `TabRole.prominent` (one tab; search gets it by default) | The search tab is the separate circle at the trailing end of the tab bar. |
| `toolbarMinimizationBehavior`, `ToolbarOverflowMenu`, `.topBarPinnedTrailing` | In the chat, the title bar shrinks on scroll; the session menu (⋯) stays pinned. |
| `crossFade` sheet transition; `TabsPickerStyle`; `reorderable()` | Cross-fade is the Reduce Motion form of every sheet. |
| SF Symbols 8 (7,000+ symbols; Draw On/Off, Magic Replace by default, Wiggle, Breathe, Rotate, Variable Draw) | Send ↔ Stop uses Magic Replace; the finished tick uses Draw On. |
| Resizable iPhone apps; iPhone Duo (bars move to the side; HIG/designing-for-iphone-duo, new 9 Sep 2026) | Layout uses safe areas and size classes only, no fixed 402 pt assumptions. Not drawn this round. |
| New HIG pages: design-principles (8 Jun 2026), snippets; HIG/generative-ai updated: "Consider consequences and get permission before performing irreversible or potentially problematic tasks", give specific feedback instead of "Processing…", offer "Edit, Undo, Retry" | Matches the hub's own rule: a permission or a plan is never answered in one tap from a list. The working state always names what Claude is doing. |
| Live Activities: a limited-width form (28 pt circle) when two or more activities share the island on iPhone 18 Pro | The minimal form is the status orb alone. |
| Scene life cycle and a launch screen are required | Engineering note only. |

Current hardware and system at the time of writing: iPhone 18 Pro, iOS 27.3.

## 3. Component rules used

- **Tab bars** (HIG/tab-bars): they "support navigation, not… actions"; "Prefer filled symbols";
  "Reserve badges for critical information"; a floating glass bar; an accessory above it that
  minimises with the bar on scroll ("like the MiniPlayer in Music"); the search tab sits at the
  trailing end; "Place search at the bottom if there's room".
- **Toolbars** (HIG/toolbars): large title on root screens; the standard Back and Close (no text
  "Back"); one `.prominent` action on the trailing side; at most three groups.
- **Sheets** (HIG/sheets): medium and large detents, a grabber, swipe to dismiss, one sheet at a
  time, Cancel leading and Done trailing; half sheets are inset with a larger radius and turn more
  opaque at full height.
- **Alerts and action sheets** (HIG/alerts, HIG/action-sheets): alerts sparingly; action sheets for
  intentional choices, coming from the element that opened them.
- **Buttons** (HIG/buttons): a 44×44 pt hit region; one or two prominent buttons per view.
- **Toggles, segmented controls, lists**: a switch only in a list row; at most five segments;
  larger rows; title-case section headers.
- **Motion** (HIG/motion): purposeful, brief, cancellable. Under Reduce Motion: tighter springs,
  fades in place of movement on x, y or z, and no animated blur. SwiftUI's default spring is
  `spring(duration: 0.5, bounce: 0.0)`.
- **Haptics** (HIG/playing-haptics, DOC/swiftui/sensoryfeedback): notification success, warning,
  error; impact light, medium, heavy; selection.
- **Typography** (HIG/typography): Large Title 34/41, Title 1 28/34, Title 2 22/28, Title 3 20/25,
  Headline 17/22 semibold, Body 17/22, Callout 16/21, Subhead 15/20, Footnote 13/18, Caption 1
  12/16, Caption 2 11/13; never under 11 pt; Dynamic Type up to AX5.
- **Accessibility** (HIG/accessibility): 4.5:1 for text up to 17 pt, 3:1 from 18 pt or bold;
  Reduce Transparency, Reduce Motion, Increase Contrast, Dynamic Type, VoiceOver.
- **Onboarding** (HIG/onboarding): "fast, fun, and optional". The pairing code field uses the
  `oneTimeCode` content type; the token lives in the Keychain. A VPN connection does not trigger the
  local-network permission prompt, so Tailscale costs no extra system dialog.
- **Offline** (HIG/loading, HIG/launching): "show cached or placeholder data and a nonintrusive label".

## 4. Live Activities, widgets, notifications

- **Live Activities** (HIG/live-activities, DOC/activitykit): compact, minimal, expanded and Lock
  Screen forms are all required. Compact: 52.33×36.67 pt each side; expanded and Lock Screen:
  371×84–160 pt on the 393 pt class. Up to 8 hours active plus 4 hours on the Lock Screen; 4 KB of
  data. "Update only when new content is available". "Don't use push notifications alongside Live
  Activities for the same updates". Interactivity is "a single element". Server side:
  `apns-push-type: liveactivity`, push-to-start tokens, `LiveActivityIntent`.
- **Widgets** (HIG/widgets): small 158×158, medium 338×158; Lock Screen circular 72×72,
  rectangular 160×72, inline.
- **Notifications** (HIG/notifications, DOC/usernotifications): up to four actions; "Avoid
  providing an action that merely opens your app"; levels passive, active, time-sensitive
  (time-sensitive only for things that matter now or within the hour).

## 5. Mobbin: patterns worth taking

| App | Pattern taken | Link |
|---|---|---|
| Cursor (iOS) | A "plan ready" bar that sits above the composer with one action; a "Changes 4" file list; chips for the pull request | https://mobbin.com/screens/0fc4b282-1507-4e4c-bbcd-b69ced5e34d3 · https://mobbin.com/screens/e854b6bd-ebee-4b29-8a4b-f6dcf2deca55 |
| Perplexity | A folded step list under the answer in progress | https://mobbin.com/screens/70c2d0ff-7e27-41db-9f2a-1dcdd3a4b43b |
| Manus | A task list with progress; Stop lives in the composer | https://mobbin.com/screens/a122d298-fe12-4027-a567-a7ec866c8c01 |
| Muse | A step sheet with "In progress" | https://mobbin.com/screens/e1abc323-7bcd-408e-b883-5ddb143b7b06 |
| GitHub | A floating glass tab bar; pull request status, checks and merge box | https://mobbin.com/screens/b24ae1c9-d18f-43f8-86ec-07ea0c298959 |
| ChatGPT | A diff sheet with Modified / All files; a "Remote control" connections sheet | https://mobbin.com/screens/9206dbac-b3b3-4c1d-ab41-9b70eb627610 · https://mobbin.com/screens/e2433fd5-d656-4693-af26-e24a5565c6e7 |
| v0 | A glass sheet with its own header | https://mobbin.com/screens/83af5068-a1d3-49cd-9c14-456540965fab |
| YouTube | "Link with TV code": the big screen shows a code, the phone types it | https://mobbin.com/flows/eddbf94d-3a86-4fb0-80c2-d8f7124b465c |
| Comet | "Adding a device" | https://mobbin.com/flows/149a9ec2-a811-4de5-ad77-5b3a9db59c60 |
| Brave | Sync code between devices | https://mobbin.com/flows/ae4a3ec3-4c08-4149-91f4-5f19953b1fa5 |

What we do differently, on purpose:

1. Agent apps put Approve on the list. Here a permission or a plan is never answered from a list:
   the list opens the session, where the command or the plan is in view (the hub's own rule).
2. They show option buttons with their own labels. Here the options are the ones Claude Code shows,
   in its order, with equal weight, because the hub reads them from the real session.
3. They show one agent. Here Home is an inbox across every session on the Mac.

## 6. Gaps and numbers not from Apple

- Apple publishes no bar heights. The tab bar inset (21 pt) is from learnui.design, unsourced there.
- Screen facts (402×874 pt at 3x, display corner radius 62, safe areas 62 top and 34 bottom) are
  from useyourloaf.com and the Xcode simulator's `capabilities.plist`, not from the HIG.
- Apple's own iOS 27 Figma kit (figma.com/community/file/1651309003795292092/ios-and-ipados-27) was
  not opened; before build, check glass metrics against it.
- The iOS 27 newsroom release was not found; WWDC26 quotes are via a summariser.
- The mock-ups imitate glass with CSS blur. Real Liquid Glass lenses and reacts to motion: judge
  the material on a device, not on the canvas.

## 7. Round 2 (19 Dec): what was and was not researched

No new outside research was done for round 2: no Mobbin search and no Apple page was read again.
The round rests on sections 1 to 6 above and on a second read of the hub's code:
`hub/ui/brief.js` (the 55 drawings, the starters, the kinds), `hub/ui/newsession.js` (the run's
steps and words), `hub/ui/app.js` (New project, the project page, Memory, Dreams),
`hub_catcher.py`, `hub_preview.py` and the session record's `media`.

Platform behaviour the media design leans on, from memory and to be checked against Apple's
documentation when it is built:
- the system video player (AVKit) gives play, scrub, mute, full screen, Picture in Picture and
  AirPlay without custom controls;
- the in-app Safari view (`SFSafariViewController`) runs outside the app's process and shares
  none of its data, so a page opened from a link cannot see the hub token;
- Quick Look previews PDFs, images, audio, video and text, with the system Share;
- the zoom transition (`matchedTransitionSource`) used for sessions (motion #9) also carries a
  thumbnail to full screen.
