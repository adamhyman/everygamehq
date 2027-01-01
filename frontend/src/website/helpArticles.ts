// The Help articles, at /help/<slug>. Each says how to do one thing on EveryGameHQ, in the words the site's buttons use.
// In the text, **Button name** is shown in bold, and [words](/help/other-article) links to another page of the site.
// Each heading can be linked to: /help/calendar-app#android-phones opens that article at "Android phones".

export type HelpAudience = 'parents' | 'coaches' | 'players';

export type HelpBlock =
  | { h: string }
  | { p: string }
  // Numbered steps.
  | { steps: string[] }
  // A bulleted list.
  | { list: string[] }
  // A tip or warning, set apart from the rest.
  | { tip: string };

export type HelpArticle = {
  slug: string;
  title: string;
  summary: string;
  for: HelpAudience[];
  body: HelpBlock[];
};

export const HELP_AUDIENCES: { key: HelpAudience; label: string }[] = [
  { key: 'parents', label: 'Parents' },
  { key: 'coaches', label: 'Coaches' },
  { key: 'players', label: 'Players' },
];

const EVERYONE: HelpAudience[] = ['parents', 'coaches', 'players'];

export const HELP_ARTICLES: HelpArticle[] = [
  {
    slug: 'getting-started',
    title: 'Create an account and log in',
    summary: 'Sign up as a player, parent, or coach, and log in with a code instead of a password.',
    for: EVERYONE,
    body: [
      { p: 'EveryGameHQ has no passwords. Each time you log in, we send a 6-digit code to your phone or email.' },
      { h: 'Create an account' },
      {
        steps: [
          'Go to everygamehq.com and choose **Don\'t have an account? Create one**.',
          'Pick what best describes you. A **Player** RSVPs and signs up for events themselves and tracks their own stats and practice. A **Parent / Guardian** adds their children as players, signs them up for events, and tracks their stats and practice. A **Coach** creates events and teams. You can add more roles later on **Account**, under **Profile**.',
          'Enter your name, date of birth, and phone number, then choose **Send me a code**.',
          'Type the code we text you and choose **Finish signing up**.',
        ],
      },
      {
        tip: 'Players under 18 can\'t make their own account. A parent or guardian signs up first and then adds them. The sign-up page offers a link the player can text to their parent.',
      },
      { h: 'Log in' },
      {
        steps: [
          'Enter your email or phone number and choose **Send me a code**.',
          'Type the 6-digit code and choose **Log in**.',
        ],
      },
      { tip: 'Codes can take a minute to arrive. If an email code doesn\'t show up, check your spam folder, or choose **Send a new code**.' },
      { h: 'Next steps' },
      {
        list: [
          'Parents: [add your child](/help/add-your-child).',
          'Coaches: [set your hours and locations](/help/coach-availability) or [make a team](/help/make-a-team).',
          'Everyone: [add your calendar to your phone](/help/calendar-app).',
        ],
      },
    ],
  },
  {
    slug: 'add-your-child',
    title: 'Add your child',
    summary: 'Add a player under 18 to your account so you can manage their schedule, sign-ups, and photos.',
    for: ['parents'],
    body: [
      { p: 'Youth players don\'t sign up themselves. A parent or guardian adds them, and then manages their account until they\'re 18. Coaches don\'t add players: see [your child\'s coaches](/help/your-childs-coaches).' },
      {
        steps: [
          'Go to **Account**.',
          'Choose **+ Add a youth player**.',
          'Pick how you\'re related to them.',
          'Enter their first name, last name, and date of birth.',
          'Optionally, give them a username (for their own page once they\'re 18), and their own email or phone. Players under 18 don\'t have a public player page.',
          'Choose **Add player**.',
        ],
      },
      { p: 'They now appear in your list on the Account page. Pick their name to see the same tabs as your own account: **Profile**, **Login**, **Notifications**, **Calendar**, and **Family**. See [your account settings](/help/account).' },
      {
        tip: 'If you\'re a coach, add **Parent** to your account first to add your own child.',
      },
      { h: 'Letting your child use the app' },
      {
        p: 'Parents can make a one-time login link so a child can use EveryGameHQ on their own phone or computer, on the website or in the app. On the Account page, pick your child and open **Login**, then under **Log Sam in on their device** (with your child\'s name), choose **Make a login link**. Send it to your child, who opens it and chooses **Log in**. The link works once and expires after 7 days.',
      },
      { h: 'Removing a player' },
      { p: 'Pick the player, open **Family**, then choose **Remove from my players**. Their stats stay on their account. If they have other parents or guardians, those people are told.' },
      { p: 'To deactivate or delete your child\'s account instead, open **Login**. See [your account settings](/help/account#deactivate-or-delete-your-account).' },
    ],
  },
  {
    slug: 'invite-a-parent',
    title: 'Invite another parent or guardian',
    summary: 'Give a co-parent, grandparent, or guardian access to your child\'s account.',
    for: ['parents'],
    body: [
      { p: 'Each parent or guardian who accepts an invite can see the child\'s schedule and stats, sign them up for events, and manage their account.' },
      {
        steps: [
          'Go to **Account**, pick the child, and open **Family**.',
          'Under **Invite a parent or guardian**, choose how they\'re related to your child.',
          'Enter their email or phone number and choose **Invite**.',
          'An email invite is sent for you. For a phone number, choose **Copy message** or **Open in Messages** and send the text from your own phone.',
        ],
      },
      { p: 'Invites that haven\'t been accepted yet are listed under **Waiting to accept**, where you can send one again or cancel it.' },
      { h: 'Players who run their own account' },
      {
        p: 'Players under 19 who have their own account can ask someone to be their parent or guardian. On **Account**, under **Family**, then **Parents and guardians**, they pick how the person is related to them, enter that person\'s username, and choose **Send invitation**.',
      },
    ],
  },
  {
    slug: 'calendar-app',
    title: 'See your schedule in Google, Apple, or Outlook Calendar',
    summary: 'Subscribe once and your practices, games, and events show up in your phone\'s calendar.',
    for: EVERYONE,
    body: [
      { p: 'Your EveryGameHQ calendar has its own private link. Add it to your calendar app once, and new events and changes appear there by themselves.' },
      { h: 'Find your calendar link' },
      {
        list: [
          'Players and parents: go to **Calendar**. The link is on the **Calendar** tab, under **Add to your calendar app**. A parent\'s link already includes their children\'s schedules.',
          'Coaches: go to **Calendar**. The link is on the **Calendar** tab, under **Add to your calendar app**.',
          'It\'s also on **Account**, under **Calendar**.',
          'A link with only one child\'s schedule, for that child\'s own phone: go to **Account**, pick the child, open **Calendar**, and find **A calendar link just for Sam** (with your child\'s name).',
        ],
      },
      { h: 'Apple Calendar (iPhone, iPad, Mac) or Outlook' },
      { p: 'Choose **Apple or Outlook Calendar**. Your device asks whether to subscribe. Say yes.' },
      { h: 'Google Calendar' },
      { p: 'Choose **Google Calendar**. Google Calendar opens with the link filled in. Choose **Add**.' },
      { h: 'Android phones' },
      {
        p: 'Use the **Google Calendar** button. The Google Calendar app on Android can\'t add a calendar from a link, so do this on a computer, signed in to the same Google account. The calendar then shows up in the app on your phone. If it doesn\'t, open the Google Calendar app, go to Settings, pick the EveryGameHQ calendar, and turn on **Sync**.',
      },
      { tip: 'No computer handy? In your phone\'s browser, turn on **Desktop site** before choosing the Google Calendar button.' },
      { h: 'How quickly changes show up' },
      {
        p: 'Apple and Outlook check for changes about every hour. Google can take up to a day. Last-minute changes, like a cancelled practice, also come as notifications on EveryGameHQ, by email, and by text when it\'s within 24 hours, so you hear about them sooner.',
      },
      { h: 'Keep the link private' },
      {
        p: 'Anyone with the link can see the schedule, so only share it with family. If it gets shared by mistake, choose **Get a new link**. The old link stops working, so add the new one to your calendar app again.',
      },
    ],
  },
  {
    slug: 'team-schedule',
    title: 'Say who\'s coming to practices and games',
    summary: 'Answer Going, Maybe, or Can\'t go for each of your team\'s events.',
    for: ['parents', 'players'],
    body: [
      {
        steps: [
          'Go to **Teams** and open the team.',
          'In **Schedule**, find the practice or game.',
          'Choose **Going**, **Maybe**, or **Can\'t go**.',
        ],
      },
      { p: 'Your team\'s coaches see everyone\'s answers. You\'re told when an event is added, moved, or cancelled.' },
      {
        p: 'Youth players whose parents answer for them can still pick an answer: it goes to their parents, who choose **Approve** or **Decline** on **Home** or **Notifications**. Until a parent answers, the player can pick a different answer, or choose **Take it back**.',
      },
      { tip: 'Your team\'s events are also on your **Calendar**, and in your phone\'s calendar if you [subscribe to it](/help/calendar-app).' },
      { h: 'Joining a team' },
      { p: 'When a coach invites your child to a team, an invitation shows on the team\'s page. Choose **Say yes** or **No thanks**.' },
    ],
  },
  {
    slug: 'event-sign-up',
    title: 'Sign up for a coach\'s event',
    summary: 'Save a spot at a clinic, camp, or class for yourself or your children.',
    for: ['parents', 'players'],
    body: [
      { p: 'Coaches share a link to each event\'s page. Anyone can see the page. You log in to sign up.' },
      {
        steps: [
          'Open the event link the coach sent you, or find the event on the coach\'s page.',
          'Log in if you aren\'t already.',
          'Under **Who\'s going?**, choose **Sign up** next to yourself or each child who\'s going.',
        ],
      },
      { p: 'To give up a spot, choose **Cancel** next to that person.' },
      {
        list: [
          'If the event is for certain ages and we don\'t know a child\'s date of birth, you\'re asked to confirm they\'ll be the right age.',
          'When every spot is taken, the page says the event is full.',
          'Youth players ask a parent to sign them up, unless their parent has let them sign up on their own.',
        ],
      },
      {
        p: 'A youth player chooses **Ask a parent to sign me up**. Their parents see the request on **Home** and **Notifications**, and choose **Approve** to sign them up or **Decline**. The player is told either way, and also when a parent signs them up without being asked.',
      },
    ],
  },
  {
    slug: 'your-childs-coaches',
    title: 'Your child\'s coaches',
    summary: 'Which coaches can see your child\'s stats and record their practice, and for how long.',
    for: ['parents', 'coaches'],
    body: [
      { p: 'There\'s nothing to set up. A coach coaches your child while either of these is true:' },
      {
        list: [
          'Your child is on a team they\'re a head or assistant coach of.',
          'Your child went to one of their events, like a clinic or lesson, in the last 6 weeks.',
        ],
      },
      { p: 'While they coach your child, they can see your child\'s stats, record their games and practice, and tag them in photos. They can\'t change your child\'s profile or sign them up for anything; that\'s up to you.' },
      { p: 'A coach\'s page shows which of your children they coach now.' },
      {
        tip: 'Coaches: the players you coach are listed on your **Account** page. For a year after you coached a player on a team or at one of your events, you can invite them to your own teams without typing their name.',
      },
    ],
  },
  {
    slug: 'message-families',
    title: 'Message families and invite them to events',
    summary: 'Send news and event invites to the families of players you\'ve coached in the last year, with their names filled in.',
    for: ['coaches'],
    body: [
      { p: 'Messages go to the families of players you coached in the last year, on one of your teams or at one of your events. A youth\'s parents and guardians get them, never the youth; adult players get their own. Each person gets one, however many of their children you coached.' },
      { h: 'Write a message' },
      {
        steps: [
          'Go to **Marketing** (in the header, or on Home).',
          'Choose **News**, or **Invite to an event** and pick the event.',
          'Under **Send as**, choose **Message in EveryGameHQ** or **Email**.',
          'Under **Who it\'s for**, choose all players, youth players, or adult players, and if you like, the youngest and oldest age and the events they came to. **See who** lists everyone it goes to, and it says how many of them won\'t be reached.',
          'Write your message. Choose a fill-in, like **{first name}** or **{player}**, to put each family\'s names in it. Below it, see what each person will get.',
          'Choose **Send**, or **Save draft** to finish it later from **Drafts**.',
        ],
      },
      { p: 'A message in EveryGameHQ goes into each family\'s own conversation with you in **Messages**, so nobody sees who else got it, and replies come to you there. It says it was sent to families, and they\'re told about it as they chose for messages. Conversations that only have your message stay at the bottom of your list until someone answers. People who blocked you in Messages don\'t get it.' },
      { p: 'An email goes to each family\'s inbox, with a link to reply to you in Messages. People who turned off emails from coaches, or haven\'t verified an email address, don\'t get it.' },
      { p: '**{player}** is the first names of their children it\'s for, like "Kim and Lee". Adult players get the message themselves, with **{player}** as "you", or you can write them something else under **For adult players**.' },
      { p: 'Ages are on the day you send it. Players with no date of birth are left out when you choose an age, unless you choose **Include players with no date of birth**.' },
      { p: 'When you invite families to an event, families who are already signed up, or already invited, aren\'t invited again. Each invite has a button to the event\'s page, where they sign up. **Invite past players** on the event\'s page opens the Message Builder with it chosen.' },
      { tip: 'An organization\'s admins send messages from the organization, to its players: choose **From** and the organization at the top of Marketing. Its events\' invites come from the organization too. Sent as a message, each family gets it in their conversation with the organization, which all of its admins see and answer in as the organization.' },
      { p: 'You can send 5 messages and invites a week. Families can reply to you in Messages, and stop your messages, your emails, or both, at any time: **Stop messages like this** under a message, the link in an email, or the Contact Center on their Account page. Stopping them doesn\'t stop you messaging them yourself.' },
    ],
  },
  {
    slug: 'messages',
    title: 'Messages and team chats',
    summary: 'Message coaches, parents, and players, start a group, and talk with your team.',
    for: EVERYONE,
    body: [
      { p: 'Adults on EveryGameHQ can message each other: coaches, parents and guardians, and adult players. Players under 18 can\'t be messaged; their parents and guardians get messages for them.' },
      { h: 'Send a message' },
      {
        steps: [
          'Go to **Messages** and choose **New message**.',
          'Choose people from your teams, or type a name or username under **Find someone**.',
          'Write your message and choose **Send**. If you chose more than one person, give the group a name if you like, and choose **Start the group**.',
        ],
      },
      { p: 'You can also choose **Message** on someone\'s coach or player page.' },
      { h: 'Message all of a player\'s parents' },
      { p: 'Under **Message a player\'s parents and guardians** on **New message**, choose the player. This starts a group with all of their parents and guardians, so everyone reads the same thing. Anyone added as their parent or guardian later isn\'t added to it, but anyone in a group can add people to it.' },
      { h: 'Team chats' },
      { p: 'Every team has a chat for its coaches and team manager, its adult players, and the parents and guardians of its players. People join and leave it as they join and leave the team. Open it from **Messages**, or choose **Team chat** on the team\'s page. The admins of the organization or league the team plays in can read it and post in it too.' },
      { p: 'Coaches can choose **Only coaches post**, so the chat is for announcements; everyone else can still read it. Coaches can also remove messages in their team\'s chat.' },
      { h: 'Polls' },
      { p: 'Coaches and admins can ask the team a question in its chat: choose **New poll**, write the question and the answers to choose from, and choose whether it closes at a time or when you close it. Then choose **Ask the team**.' },
      { p: 'Each player on the team gets one answer. Adult players answer for themselves, and any of a player\'s parents or guardians answers for them, so a parent with two children on the team answers for each. Choose an answer under **Answer for** your child\'s name; choose it again to take it back, or another to change it. Everyone in the chat sees who answered what, like **Kim Kay (Dan Kay)** when Dan answered for Kim, and who hasn\'t answered yet.' },
      { h: 'Mute, remove, report, and block' },
      {
        list: [
          'To stop hearing about new messages in a conversation, open it and choose **Mute**.',
          'To remove a message you sent, tap it and choose **Remove**. Everyone sees that a message was removed.',
          'To report a message to EveryGameHQ, tap it, choose **Report**, pick why, and choose **Report** again. You won\'t see it after that unless you choose **Show it**, and once two people report it, nobody sees it while EveryGameHQ looks into it. They aren\'t told who reported it.',
          'To stop someone messaging you, open your conversation with them and choose **Block**. They can\'t message you one to one or add you to groups, and they aren\'t told.',
          'A message a coach or organization sent to many families from their Marketing page says so under it. To stop those but still hear from the coach, choose **Stop messages like this**.',
          'An organization\'s messages come in a conversation with the organization, and any of its admins can answer. To stop it messaging you, open the conversation and choose **Block**.',
          'To report someone who sends you unwanted messages, open your conversation with them, choose **Report**, and pick why. EveryGameHQ sees their messages to you with your report, and they aren\'t told who reported them.',
          'To leave a group, open it and choose **Leave**.',
        ],
      },
      { p: 'If you run a team, you\'re told when a message in its chat or a photo on its page is reported, but not who reported it. When you report something, you\'re told once EveryGameHQ has looked into it. If EveryGameHQ removes something you posted, you\'re told that too.' },
      { h: 'Hearing about new messages' },
      { p: 'New messages show a number next to **Messages** (in the app, in **Inbox**). They\'re also sent to your phone if you have the app, and you get one email a day at 6:00 PM about conversations with new messages. To change that, go to **Account**, open **Notifications**, and find **Messages**.' },
    ],
  },
  {
    slug: 'coach-availability',
    title: 'Set your coaching hours, locations, and days off',
    summary: 'Tell families where and when you coach. Change single days when plans change.',
    for: ['coaches'],
    body: [
      { p: 'Everything here is on your **Calendar** page. Times are in your time zone, which is shown at the top of the page.' },
      { h: 'Set it up once' },
      { p: 'On the **Settings** tab:' },
      {
        list: [
          '**Locations**: the gyms, fields, and courts where you coach. If you coach more than one sport, check the ones you coach at each. Your hours there are for all of them.',
          '**Travel time**: how long it takes to get between your locations.',
          '**Weekly hours**: the hours you\'re usually available each day of the week, and where. Choose **Save weekly hours**.',
          '**Days off**: the holidays you don\'t work. Choose **Save days off**.',
        ],
      },
      { h: 'Change a single day' },
      {
        steps: [
          'On the **Availability** tab, pick the date.',
          'Change the hours and choose **Save this date**, or choose **Unavailable all day**.',
          'To undo a change, choose **Use usual hours**.',
        ],
      },
      { tip: 'Switch between **Month** and **Week** views at the top of the calendar.' },
    ],
  },
  {
    slug: 'coach-events',
    title: 'Create an event that families can sign up for',
    summary: 'Run clinics, camps, and classes with a sign-up page you can share.',
    for: ['coaches'],
    body: [
      {
        steps: [
          'Go to **Calendar** and the **Events** tab.',
          'Choose **+ Add an event**.',
          'Give it a title, and under **When**, the date and time it starts and the time and date it ends. Then pick one of your locations or a new place. A new place is saved to your locations so you can use it again, unless you uncheck **Save to my locations**. If the place is for more than one sport, choose which one the event is for.',
          'Optionally, set the number of people, reserved spots, the youngest and oldest ages, a price, and a description.',
          'Save the event.',
        ],
      },
      {
        p: 'An event can end on a later date, like a lock-in from 8 PM to 8 AM, or a tournament weekend, for up to 14 days. It takes all your time until it ends. For something that meets part of each day, like a camp from 9 to 3, set it to repeat every day instead. Families can sign up until it starts.',
      },
      {
        p: "The price is for each person, in dollars, and only shows on the event page and in lists: families pay you as they usually do. For an event that repeats, it's the price of each date, and when families sign up for the whole series at once, the event page also shows the total. Leave it blank to show no price. At $0, choose whether the event page says **\"Free\"** or nothing.",
      },
      { h: 'Repeating events' },
      {
        p: 'Under **Repeats**, choose **Every day**, or **Every week** and the days of the week, and the date it repeats until. Then choose what families sign up for: **The whole series at once**, like a camp, where signing up is for every date until the first one starts, or **Each date on its own**, like a weekly clinic, where each date has its own sign-ups and spots.',
      },
      {
        p: 'To change, cancel, or delete one that repeats, pick **Just this one**, **This and the ones after**, or **All of them**. To repeat it for longer or stop sooner, choose **Edit** and change the date next to **Repeats**, then **Change the end**.',
      },
      {
        p: 'Each event has its own page for families to sign up. Give it a **Link name** for an easy address, like everygamehq.com/event/summer-camp, and share that link.',
      },
      { h: 'See who signed up, or make changes' },
      { p: 'Open the event\'s page to see everyone signed up. Choose **Edit this event** to change it. When you change its time or place, everyone signed up is told on Notifications and by email, and by text if it\'s within 24 hours.' },
      {
        p: "For an event with a price, each person signed up shows **Paid** or **Not paid**. When a family pays you, choose **Mark paid** next to their name, and **Mark not paid** to undo it. Each date of a repeating event is marked on its own. Families see it next to their sign-up on the event page.",
      },
      { h: 'Cancel an event' },
      {
        p: 'In **Edit this event**, choose **Cancel event**. Everyone signed up is told, by email too, and the event stays on their calendars, crossed out. You keep the list of who was signed up, so you can sort out refunds. If you change your mind, choose **Put it back on**. An event nobody has signed up for can be deleted instead.',
      },
      { h: 'See who canceled' },
      {
        p: 'When someone cancels their spot, you get a notification. When you cancel someone\'s spot, they and a youth player\'s parents are told. Under the event\'s sign-ups, **Canceled** lists who canceled, who did it, when, how long before the start, when they had signed up, and whether they had paid. Your **Events** tab has a **Canceled** list of the events you canceled.',
      },
      { tip: 'You can\'t sign up the players you coach yourself. Their families do that.' },
    ],
  },
  {
    slug: 'make-a-team',
    title: 'Make a team and keep its schedule',
    summary: 'Create your team, invite players and coaches, and add practices and games.',
    for: ['coaches'],
    body: [
      { h: 'Make the team' },
      {
        steps: [
          'Go to **Teams**.',
          'Under **Your own team**, choose **Make a team**.',
          'Enter the team\'s name and choose **Make the team**.',
        ],
      },
      { h: 'Add players and coaches' },
      {
        list: [
          'Under **Add players**, choose **Invite** next to players you coach, or invite someone else by their email or username. Families answer the invite, and each player joins once they say yes.',
          'Under **Coaches**, choose **Add a coach or team manager**.',
        ],
      },
      { h: 'Add practices and games' },
      {
        steps: [
          'In the team\'s **Schedule**, choose **Add an event**.',
          'Pick **Practice**, **Game**, or **Other**, and fill in when it starts and ends, and the place. For a game, you can add the opponent and whether it\'s home or away. Coaches can check **Save to my locations** on a new place to use it again on their own events and other teams.',
          'To repeat it, under **Repeats**, choose **Every day**, or **Every week** and the days of the week, and the date it repeats until.',
        ],
      },
      {
        p: 'To change or cancel an event that repeats, choose **Edit** or **Cancel event** on it, and pick **Just this one**, **This and the ones after**, or **All of them**. To repeat it for longer or stop sooner, choose **Edit** and change the date next to **Repeats**, then **Change the end**.',
      },
      {
        p: 'The team is told about new events, changes to when or where, and cancellations. Changes and cancellations are also emailed, and texted when they\'re within 24 hours. Each event shows how many players are going, maybe, or can\'t go. Families can answer until it starts.',
      },
      { h: 'Team settings and photos' },
      {
        p: 'The team\'s **Settings** tab has its name, where it plays, and its photo. Photos and videos that families add to the team\'s page wait for a coach to choose **Approve** before the team sees them.',
      },
      { h: 'A public page for the team' },
      {
        p: 'Only the team sees its page, unless you give it a public page. In **Settings**, under **Public page**, choose **On** and **Save**. Then anyone with the team\'s link, even without an account, sees its name, photo, where it plays, and its coaches. They never see its players or their families, its photos and videos, or how to reach the coaches.',
      },
      {
        p: 'Under **Schedule on the public page**, choose **Hidden**, **Days and times**, or **Days, times, and places** (with addresses). Notes and who\'s coming are only for the team. For a league\'s team, the league\'s admins choose this in the team\'s **Settings**.',
      },
    ],
  },
  {
    slug: 'run-an-organization',
    title: 'Run an organization',
    summary: 'Set up your club\'s page, choose its link, and add its admins and coaches.',
    for: ['coaches'],
    body: [
      {
        p: 'An organization, like a club or a rec department, is the group behind leagues, events, and teams. Its page lists its leagues, its upcoming events, and its teams. To start one, contact EveryGameHQ.',
      },
      { h: 'Manage your organization' },
      {
        steps: [
          'Go to **Teams**.',
          'Under **Organizations you run**, choose **Manage**.',
        ],
      },
      {
        p: 'There you can add a photo and change its name, its description, and its **Link name**, the end of its page\'s address. If you change the link name, links you already shared keep working.',
      },
      { h: 'Admins and coaches' },
      {
        list: [
          'Admins run all of the organization: its page, its staff, and each of its leagues.',
          'Coaches work its events and teams. They need a coach account.',
          'Under **Staff**, add someone by their email or username, and choose **Admin** or **Coach**. Change someone\'s role by choosing the other one next to their name.',
          'An organization always has at least one admin. To leave, add another admin first, then choose **Leave**.',
        ],
      },
      { h: 'Locations' },
      {
        p: 'Under **Locations**, choose **Add a location** for each place its events happen, like its gym. These are the organization\'s, not any coach\'s. Check each sport played there. You can also add one while adding an event.',
      },
      { h: 'Events' },
      {
        steps: [
          'Under **Events**, choose **Add an event**.',
          'Fill in the title, date, and time, and choose the **Coach running it**, any **Other coaches working it**, and one of its locations or a new place. A new place is saved to its locations, unless you uncheck **Save to the organization\'s locations**.',
          'Choose **Add event**. Its sign-up page is ready to share.',
        ],
      },
      {
        list: [
          'Every coach working it is told, it\'s on their calendar and calendar feed, and its time is taken from their hours. They see who\'s signed up.',
          'Only the organization\'s admins change it, cancel it, or remove someone from it. A coach working it sees **Edit this event** only if they\'re also an admin.',
          'When someone cancels their spot, the coach running it and the organization\'s admins are told.',
        ],
      },
      { h: 'Teams' },
      {
        p: 'Under **Teams**, choose **Make a team**, name it, and choose its **Head coach** from the organization\'s coaches. The head coach is told and runs it like their own team: inviting players and keeping its schedule. The organization\'s admins can do the same from the team\'s page.',
      },
    ],
  },
  {
    slug: 'photos',
    title: 'Share photos and videos',
    summary: 'Add photos to your coach page or a team\'s page, and approve tags of your children.',
    for: EVERYONE,
    body: [
      { h: 'On your coach page' },
      {
        steps: [
          'On your **Account** page, open the link after **Your coach page**.',
          'Under **Add photos to your page**, choose **Add a photo or video**. Photos can be up to 15 MB and videos up to 100 MB.',
          'Add a caption if you like. If you coach more than one sport, choose which one it\'s of.',
          'Choose **Add to your page**. Anyone who visits your page sees it.',
        ],
      },
      { p: 'To take one down, choose **Delete** under it.' },
      { h: 'On a team\'s page' },
      { p: 'Add photos on the team\'s page to share them with just your team. A coach approves them first.' },
      { h: 'Tags' },
      {
        list: [
          'When someone tags you or your child, the tag shows once it\'s accepted on the Notifications page. For a youth player, their parent accepts it.',
          'If a photo or video is inappropriate, choose **Report**, pick why, and choose **Report** again. It\'s hidden from everyone while EveryGameHQ looks into it, and whoever added it isn\'t told who reported it.',
        ],
      },
    ],
  },
  {
    slug: 'notifications',
    title: 'Notifications and requests',
    summary: 'Where you answer requests and hear about changes.',
    for: EVERYONE,
    body: [
      { p: 'The **Notifications** page lists things waiting for your answer, and news about what you asked for. The number next to **Notifications** at the top of the site shows how many are new. In the app, notifications and messages are both in **Inbox**, whose number counts new ones of each.' },
      { p: 'Things you might answer there:' },
      {
        list: [
          'A player asking you to be their parent or guardian.',
          'An invite to follow a youth player you were listed as the parent of.',
          'Tags in photos.',
          'A youth player\'s requests, such as to become a Junior Coach, which their parent answers.',
        ],
      },
      { p: 'Coaches and organizations that coached you or your child in the last year can send messages and invites to their events. They send them as a message in EveryGameHQ or by email. To see who can, go to **Account** and open **Contact Center**, where each one has **Messages in EveryGameHQ** and **Emails** to check or clear. You can also choose **Stop messages like this** on a message, or use the link in an email, which stops the ones sent that way.' },
      { tip: 'Parents get and answer their children\'s notifications, and are told when another parent, or the child, signs the child up for an event, or anyone else cancels the child\'s spot. Children with their own login are also told when a parent signs them up for an event or cancels their spot, and when something they\'re going to is canceled or changes.' },
      { h: 'Emails and texts' },
      {
        p: 'Everything shows on the Notifications page. To choose what you\'re also emailed and texted, go to **Account** and open **Notifications**. Notifications are grouped into kinds, like **Event changes**, **Needs your answer**, and **Teams and leagues**. For each kind, check or clear **Emails** and **App notifications**.',
      },
      {
        p: 'When an event you or your children are going to is canceled, or its time or place changes, you\'re emailed right away at first. If it\'s within the next 24 hours, you\'re texted too, at a phone number you\'ve logged in with. To stop texts, clear **Texts** under **Event changes**.',
      },
      {
        p: 'To get app notifications on your phone, log in to the EveryGameHQ app and let it send notifications. Each kind is on at first; clear **App notifications** under a kind to stop them.',
      },
      { h: 'Silent hours' },
      {
        p: 'App notifications come without a sound during silent hours. Texts wait until your silent hours end: 9:00 PM to 7:00 AM at first. Change the times under **Silent hours**, pick other times for Friday and Saturday nights, or turn silent hours off. With **Text urgent event changes anyway** checked, news about an event that starts before silent hours end, or within 2 hours after, is texted right away.',
      },
      { tip: 'Parents choose these for their children: on **Account**, pick your child and open **Notifications**.' },
    ],
  },
  {
    slug: 'your-page',
    title: 'Your player or coach page',
    summary: 'Pick a username for your own public page (from 18).',
    for: ['players', 'coaches'],
    body: [
      {
        p: 'Pick a username on your **Account** page, under **Profile**, and you get your own page: everygamehq.com/player/your-username for players, or /coach/your-username for coaches. It shows photos and videos you\'re tagged in, and a coach\'s upcoming events. Share it so people can find you. Public pages are only for people 18 and over.',
      },
      {
        p: 'Coaches can also show their email and phone number on their coach page. On your **Account** page, under **Profile**, then **On your coach page**, check **Show my email** or **Show my phone number**. Only people who are logged in see them.',
      },
    ],
  },
  {
    slug: 'account',
    title: 'Your account settings',
    summary: 'Where your profile, login, notifications, calendar, and family settings are, and how to deactivate or delete your account.',
    for: EVERYONE,
    body: [
      { p: 'Everything about you is on **Account**. Parents see their children there too: pick a name to see the same tabs for them.' },
      {
        list: [
          '**Profile**: name, username, email, phone, what you are (player, parent, coach), and for coaches, what your coach page shows. When you add or change your email, enter the code we send to it to verify it. Until then, you don\'t get emails there, and once you\'ve logged in with your phone, you can\'t log in with it.',
          '**Login**: verify your email, log out, or deactivate or delete your account. For a child, make a login link for their phone.',
          '**Notifications**: what\'s also emailed, texted, and sent to your phone, and silent hours.',
          '**Contact Center** (for you, not your children): the coaches and organizations that can send you messages and event invites, and for which of your players, who sees your email and phone number, and whether each one can reach you with messages in EveryGameHQ, emails, both, or neither.',
          '**Calendar**: your time zone and your calendar link.',
          '**Family**: your parents and guardians, or a child\'s, and who follows you.',
          '**App** (in the phone app): the app icon.',
        ],
      },
      { p: 'Settings for a team, organization, or league are on its own page, and a coach\'s hours, locations, and days off are on **Calendar**, under **Settings**. Stats and heat maps from games are on **Teams**, under **Practice** and then **Game stats**.' },
      { h: 'Log out' },
      { p: 'Choose **Log out** under **Login**, at the top of the website, or at the bottom of Account in the app. It logs you out on every phone and computer.' },
      { h: 'Deactivate or delete your account' },
      { p: 'Go to **Account** and open **Login**. If you run a team, organization, league, or event that still needs you, you\'re told what to hand off first.' },
      {
        list: [
          '**Deactivate my account**: you\'re logged out everywhere, and nobody sees you on EveryGameHQ: not on team rosters, as anyone\'s coach, or on your page. You get no emails or texts. Nothing is deleted. Log in any time to make it active again.',
          '**Delete my account**: it\'s deactivated right away, and deleted for good 90 days later, with its stats, practice, photos, and videos. Log in before then to keep it. Stats and practice you recorded for other players stay on their accounts.',
        ],
      },
      { p: 'Children only you are parent or guardian of are deactivated or deleted with your account. We email you either way.' },
      { tip: 'Youth players ask a parent or guardian. Parents deactivate or delete a child\'s account from the child\'s **Login** tab, and make a deactivated one active again there. The child\'s other parents and guardians are emailed.' },
    ],
  },
  {
    slug: 'app-icon',
    title: 'Change the app icon',
    summary: 'Pick how EveryGameHQ looks on your phone\'s home screen.',
    for: EVERYONE,
    body: [
      {
        steps: ['Open the EveryGameHQ app on your phone.', 'Go to **Account** and open **App**.', 'Tap the icon you want.'],
      },
      { tip: 'On Android phones, it can take a moment for the home screen to show the new icon.' },
    ],
  },
  {
    slug: 'growing-up',
    title: 'Junior Coach at 16, your own account at 18',
    summary: 'How youth players start coaching and take over their own account.',
    for: ['players', 'parents'],
    body: [
      { h: 'Become a Junior Coach (16 and older)' },
      {
        p: 'On **Account**, under **Profile**, choose **Ask to be a Junior Coach**. A parent approves it. Junior Coaches can coach younger players whose parents ask them to. They, or their parent, can turn it off at any time.',
      },
      { h: 'Switch to your own adult account (18 and older)' },
      { p: 'You need a verified email or phone number. If you don\'t have one, ask a parent to add your email, then verify it on **Account**, under **Login**.' },
      {
        steps: [
          'On **Account**, under **Profile**, choose **Switch to an adult account**.',
          'Check what you are: player, parent, coach, or more than one.',
          'Save.',
        ],
      },
      {
        p: 'Once you have an adult account, you decide who follows you. On **Account**, under **Family**, then **Following you**, you can remove a parent or guardian. Your calendar link is replaced when you switch, so add the new one to your calendar app.',
      },
    ],
  },
];

export const helpArticle = (slug: string) => HELP_ARTICLES.find((a) => a.slug === slug);

// The words of an article, for searching.
export function helpText(article: HelpArticle) {
  const parts = [article.title, article.summary];
  for (const b of article.body) {
    if ('h' in b) parts.push(b.h);
    else if ('p' in b) parts.push(b.p);
    else if ('tip' in b) parts.push(b.tip);
    else if ('steps' in b) parts.push(...b.steps);
    else parts.push(...b.list);
  }
  return parts.join(' ').replace(/\*\*|\[|\]\([^)]*\)/g, '').toLowerCase();
}
