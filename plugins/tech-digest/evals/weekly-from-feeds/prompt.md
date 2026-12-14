---
description: Weekly digest from pasted RSS and Atom feed XML for 2026-12-07..13. The script must drop the entries outside the week (6.12.1, v9.0.0), the 6.13 mainline release and the breaking Claude Code change go under 중요, and the weekly sections appear. Made-up data on example.org.
tags: [digest, weekly, feeds]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Write this week's tech digest for 2026-12-07 to 2026-12-13 from the two feeds below. I copied the XML; don't fetch anything.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>The Linux Kernel Archives</title>
<item><title>6.13: mainline</title><link>https://example.org/kernel/6.13</link><pubDate>Sun, 13 Dec 2026 22:10:00 +0000</pubDate></item>
<item><title>6.12.4: stable</title><link>https://example.org/kernel/6.12.4</link><pubDate>Thu, 10 Dec 2026 12:00:00 +0000</pubDate></item>
<item><title>6.12.1: stable</title><link>https://example.org/kernel/6.12.1</link><pubDate>Mon, 30 Nov 2026 12:00:00 +0000</pubDate></item>
</channel></rss>
```

```xml
<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Release notes from claude-code</title>
<entry><title>v9.1.0</title><link rel="alternate" href="https://example.org/claude-code/v9.1.0"/><updated>2026-12-09T18:00:00Z</updated><content type="html">&lt;p&gt;Breaking: plugin hooks no longer receive the legacy &lt;code&gt;cwd_hint&lt;/code&gt; field; read &lt;code&gt;cwd&lt;/code&gt; instead.&lt;/p&gt;</content></entry>
<entry><title>v9.0.2</title><link rel="alternate" href="https://example.org/claude-code/v9.0.2"/><updated>2026-12-08T18:00:00Z</updated><content>Fix a typo in /help.</content></entry>
<entry><title>v9.0.0</title><link rel="alternate" href="https://example.org/claude-code/v9.0.0"/><updated>2026-12-01T18:00:00Z</updated><content>New /plugin browser.</content></entry>
</feed>
```
