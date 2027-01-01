"""The HTML version of every email, made from its plain text, so each email is written once, as text.

The text is paragraphs separated by blank lines. A paragraph that ends with a web address ("See it and sign up:
https://...") is a link: the first becomes a button, and everything after the button is the email's small print, like
why they got it and where to change that. Lines starting with "- " are a list, each item linked to the address on the
line under it. A login or verification code is shown large. Paragraphs someone wrote, like a coach's message, are
shown as they are: a web address in them is a link, never the button."""

import re

from django.conf import settings
from django.template.loader import render_to_string
from django.utils.html import escape, format_html, format_html_join, mark_safe

LINKED = re.compile(r'(?P<label>.*?):?\s*(?P<url>https?://\S+)', re.S)
URL = re.compile(r'https?://\S+')
# Longer than this, what a link is for stays as text above a button.
BUTTON_TEXT = 40

BUTTON_STYLE = (
    'display:inline-block;padding:13px 26px;border-radius:10px;background:#d9480f;color:#ffffff;'
    "font:700 16px/1.2 -apple-system,'Segoe UI',Helvetica,Arial,sans-serif;text-decoration:none"
)


def logo_url(dark=False):
    """The logo's address on the website, or None when there's no website set up."""
    if not settings.WEB_APP_URL:
        return None
    return f'{settings.WEB_APP_URL}/email/logo{"-dark" if dark else ""}.png'


def text_html(text):
    """Text with its line breaks kept, and any web address in it a link."""
    parts, last = [], 0
    for m in URL.finditer(text):
        parts.append(escape(text[last:m.start()]))
        parts.append(format_html('<a href="{0}" style="color:#1971c2">{0}</a>', m.group()))
        last = m.end()
    parts.append(escape(text[last:]))
    return mark_safe(''.join(parts).replace('\n', '<br>'))


def split_last_sentence(label):
    """('Earlier sentences.', 'the last one'): a link's words go on its last sentence."""
    before, _, last = label.rpartition('. ')
    return (f'{before}.' if before else ''), last


def list_html(paragraph):
    """A heading, if any, then the "- " items, each linked to the address on the line under it."""
    heading, items = [], []
    for line in paragraph.split('\n'):
        if line.startswith('- '):
            items.append([line[2:], None])
        elif items and URL.fullmatch(line.strip()):
            items[-1][1] = line.strip()
        elif items:
            items[-1][0] += f' {line.strip()}'
        else:
            heading.append(line)
    rows = format_html_join(
        '', '<li style="margin:0 0 6px">{}</li>',
        ((format_html('<a href="{}" style="color:#1971c2">{}</a>', url, text) if url else text,) for text, url in items),
    )
    title = format_html('<p style="margin:0 0 6px;font-weight:700">{}</p>', '\n'.join(heading)) if heading else ''
    return format_html('{}<ul style="margin:0;padding-left:20px">{}</ul>', title, rows)


def blocks(body, secret=None, written=None):
    """The pieces of the email, in order: [(where, html)], where is 'main', 'button', or 'small' for small print.
    written: paragraphs shown as they are."""
    found, button = [], False
    written = {p.strip() for p in written or ()}
    where = lambda: 'small' if button else 'main'
    for paragraph in (p.strip('\n') for p in body.split('\n\n')):
        if not paragraph.strip():
            continue
        linked = LINKED.fullmatch(paragraph.strip())
        if paragraph.strip() in written:
            found.append((where(), format_html('<p style="margin:0">{}</p>', text_html(paragraph))))
        elif any(line.startswith('- ') for line in paragraph.split('\n')):
            found.append((where(), list_html(paragraph)))
        elif linked and not button:
            before, last = split_last_sentence(linked['label'].strip())
            if len(last) > BUTTON_TEXT:
                before, last = linked['label'].strip().rstrip('.') + '.', 'Open EveryGameHQ'
            if before:
                found.append(('main', format_html('<p style="margin:0">{}</p>', text_html(before))))
            found.append(('button', format_html('<a href="{}" style="{}">{}</a>', linked['url'], BUTTON_STYLE, last or 'Open')))
            button = True
        elif linked:
            before, last = split_last_sentence(linked['label'].strip())
            link = format_html('<a href="{0}" style="color:inherit">{1}</a>', linked['url'], last or linked['url'])
            found.append((where(), format_html('<p style="margin:0">{}{}{}.</p>', before, ' ' if before else '', link)))
        else:
            found.append((where(), format_html('<p style="margin:0">{}</p>', text_html(paragraph))))
            if secret and secret in paragraph:
                found.append((where(), format_html(
                    '<p style="margin:0;font-size:32px;font-weight:700;letter-spacing:6px;'
                    'font-family:Menlo,Consolas,monospace">{}</p>', secret,
                )))
    return found


def email_html(subject, body, secret=None, written=None):
    """The HTML version of an email whose text is body."""
    parts = blocks(body, secret, written)
    return render_to_string('accounts/email.html', {
        'subject': subject,
        # The dark mode one always: its white edge barely shows on the light background, and Gmail can't switch to it.
        'logo': logo_url(dark=True),
        'main': [html for where, html in parts if where == 'main'],
        'button': next((html for where, html in parts if where == 'button'), None),
        'small_print': [html for where, html in parts if where == 'small'],
    })
