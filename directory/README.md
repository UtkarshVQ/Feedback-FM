# The list of public stations

A small program for Cloudflare's free plan. It knows which stations are on the air right now, and it is the website where people turn the dial. The music never comes through here: everybody listens straight from the station's own computer.

## Putting it online

You need [Node](https://nodejs.org) and a free [Cloudflare account](https://dash.cloudflare.com/sign-up).

```
cd directory
npx wrangler login
python deploy.py
```

That puts it online, makes a key for the owner's page (`owner.key`, which stays out of the project), and writes its address into `address.json`. Commit and push that file: the apps look there to find the list, so it can move without anybody needing a new version.

To try it on this computer only: `python deploy.py --local`, and start the radio with `FEEDBACK_DIRECTORY=http://127.0.0.1:8787`.

## How it works

1. A station that wants to be on the list says "I'm here", with its link, about once a minute.
2. The list fetches `/card` from that link. That is where the name, the genres and the song come from, so nobody can list a station that didn't ask for it, or change what it says.
3. A station that hasn't said anything for two and a half minutes is off the list. One that stops says so, and is gone at once.

Each station has a place on the dial that it gets back every time, if it's free.

## Looking after it

`/owner` on the website opens with the key. It shows what was reported and what's on the air.

- Three different people reporting a station hide it until you decide.
- **Remove** keeps a station off for good, also under another name or from the same connection.
- **It's fine** brings it back, whatever people report.

## The limits

The free plan has 100,000 requests a day. A station uses about 1,440 when it's on all day, and somebody turning the dial about 80 an hour. Over the limit, the list stops until the next day, and nothing costs money. Listening goes on, because that doesn't pass through here.
