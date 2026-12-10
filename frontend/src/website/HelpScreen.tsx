// Help, at /help: a list of articles to search or narrow to parents, coaches, or players, and each article at
// /help/<slug>. Anyone can read them without logging in.
import { Fragment, useEffect, useMemo, useState } from 'react';
import { Pressable, Text, TextInput, View } from 'react-native';

import { useTheme } from '../theme';
import { HELP_ARTICLES, HELP_AUDIENCES, helpArticle, helpText, type HelpAudience, type HelpBlock } from './helpArticles';
import { CONTACT_EMAIL } from './LegalScreen';
import { Choice } from './ui';

export const HELP_PATH = '/help';

// The article this address is for: '' for the list of articles, or null when it isn't a Help address.
export function helpSlugFromUrl(): string | null {
  if (typeof window === 'undefined') return null;
  const m = window.location.pathname.match(/^\/help(?:\/([^/]+))?\/?$/);
  return m ? decodeURIComponent(m[1] ?? '') : null;
}

// A heading's anchor, so /help/<slug>#<anchor> opens the article at that heading: "Android phones" is android-phones.
export const headingAnchor = (heading: string) =>
  heading
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');

export const helpTitle = (slug: string) => helpArticle(slug)?.title ?? 'Help';

// Text with **bold** words and [links](/somewhere) to other pages of the site.
function Rich({ text, goTo }: { text: string; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const parts = text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/);
  return (
    <>
      {parts.map((part, i) => {
        const bold = part.match(/^\*\*([^*]+)\*\*$/);
        if (bold) return <Text key={i} style={{ fontWeight: '700' }}>{bold[1]}</Text>;
        const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (link)
          return (
            <Text key={i} accessibilityRole="link" style={{ color: t.accent }} onPress={() => goTo(link[2])}>
              {link[1]}
            </Text>
          );
        return <Fragment key={i}>{part}</Fragment>;
      })}
    </>
  );
}

function Block({ block, goTo }: { block: HelpBlock; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const text = { fontSize: 16, lineHeight: 25, color: t.text };
  if ('h' in block)
    return (
      <Text
        accessibilityRole="header"
        nativeID={headingAnchor(block.h)}
        style={{ fontSize: 20, fontWeight: '700', color: t.heading, marginTop: 20, marginBottom: 8 }}
      >
        {block.h}
      </Text>
    );
  if ('p' in block)
    return (
      <Text style={[text, { marginBottom: 12 }]}>
        <Rich text={block.p} goTo={goTo} />
      </Text>
    );
  if ('tip' in block)
    return (
      <View style={{ backgroundColor: t.chip, borderLeftWidth: 4, borderLeftColor: t.accent, borderRadius: 8, padding: 12, marginBottom: 12 }}>
        <Text style={text}>
          <Rich text={block.tip} goTo={goTo} />
        </Text>
      </View>
    );
  const items = 'steps' in block ? block.steps : block.list;
  return (
    <View style={{ marginBottom: 12 }}>
      {items.map((item, i) => (
        <View key={i} style={{ flexDirection: 'row', marginBottom: 8, paddingLeft: 4 }}>
          <Text style={[text, { width: 26, fontWeight: 'steps' in block ? '700' : '400' }]}>{'steps' in block ? `${i + 1}.` : '•'}</Text>
          <Text style={[text, { flex: 1 }]}>
            <Rich text={item} goTo={goTo} />
          </Text>
        </View>
      ))}
    </View>
  );
}

function StillStuck() {
  const { t } = useTheme();
  return (
    <Text style={{ color: t.muted, marginTop: 32, lineHeight: 20 }}>
      Still stuck? Email us at {CONTACT_EMAIL} and tell us what you were trying to do.
    </Text>
  );
}

function Article({ slug, goTo }: { slug: string; goTo: (path: string) => void }) {
  const { t } = useTheme();
  const article = helpArticle(slug);
  // Opened at a heading, like #android-phones: scroll down to it.
  useEffect(() => {
    const anchor = typeof window === 'undefined' ? '' : decodeURIComponent(window.location.hash.slice(1));
    if (anchor) document.getElementById(anchor)?.scrollIntoView({ block: 'start' });
  }, [slug]);
  const back = (
    <Pressable onPress={() => goTo(HELP_PATH)} accessibilityRole="link">
      <Text style={{ color: t.accent }}>‹ All help</Text>
    </Pressable>
  );
  if (!article)
    return (
      <View style={{ gap: 12 }}>
        {back}
        <Text style={{ fontSize: 16, color: t.text }}>We couldn't find that help page.</Text>
      </View>
    );
  // Other articles for the same people, to read next.
  const related = HELP_ARTICLES.filter((a) => a.slug !== slug && a.for.some((who) => article.for.includes(who))).slice(0, 4);
  return (
    <View>
      {back}
      <Text accessibilityRole="header" style={{ fontSize: 32, fontWeight: '800', color: t.heading, marginTop: 12 }}>
        {article.title}
      </Text>
      <Text style={{ fontSize: 17, lineHeight: 25, color: t.mutedStrong, marginTop: 6, marginBottom: 16 }}>{article.summary}</Text>
      {article.body.map((block, i) => (
        <Block key={i} block={block} goTo={goTo} />
      ))}
      {related.length > 0 && (
        <View style={{ marginTop: 24, paddingTop: 16, borderTopWidth: 1, borderTopColor: t.grid, gap: 8 }}>
          <Text style={{ fontSize: 13, fontWeight: '700', color: t.muted, textTransform: 'uppercase', letterSpacing: 0.5 }}>More help</Text>
          {related.map((a) => (
            <Text key={a.slug} accessibilityRole="link" style={{ color: t.accent, fontSize: 16 }} onPress={() => goTo(`${HELP_PATH}/${a.slug}`)}>
              {a.title}
            </Text>
          ))}
        </View>
      )}
      <StillStuck />
    </View>
  );
}

function ArticleList({ goTo }: { goTo: (path: string) => void }) {
  const { t } = useTheme();
  const [who, setWho] = useState<HelpAudience | 'all'>('all');
  const [search, setSearch] = useState('');
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const texts = useMemo(() => new Map(HELP_ARTICLES.map((a) => [a.slug, helpText(a)])), []);
  const shown = HELP_ARTICLES.filter(
    (a) => (who === 'all' || a.for.includes(who)) && words.every((w) => texts.get(a.slug)!.includes(w)),
  );
  return (
    <View style={{ gap: 16 }}>
      <View>
        <Text accessibilityRole="header" style={{ fontSize: 32, fontWeight: '800', color: t.heading }}>
          Help
        </Text>
        <Text style={{ fontSize: 17, color: t.mutedStrong, marginTop: 6 }}>How to get things done on EveryGameHQ.</Text>
      </View>
      <TextInput
        value={search}
        onChangeText={setSearch}
        placeholder="Search help, like calendar or sign up"
        placeholderTextColor={t.muted}
        accessibilityLabel="Search help"
        style={{ borderWidth: 1, borderColor: t.border, borderRadius: 8, padding: 12, fontSize: 16, color: t.text, backgroundColor: t.surface }}
      />
      <Choice options={[{ key: 'all' as const, label: 'Everyone' }, ...HELP_AUDIENCES]} value={who} onChange={setWho} />
      {shown.length === 0 && <Text style={{ color: t.muted, fontSize: 16 }}>Nothing matches. Try other words.</Text>}
      <View style={{ gap: 10 }}>
        {shown.map((a) => (
          <Pressable
            key={a.slug}
            onPress={() => goTo(`${HELP_PATH}/${a.slug}`)}
            accessibilityRole="link"
            style={({ hovered }: { hovered?: boolean; pressed: boolean }) => ({
              backgroundColor: t.surface,
              borderRadius: 12,
              padding: 16,
              borderWidth: 1,
              borderColor: hovered ? t.accent : t.grid,
              gap: 4,
            })}
          >
            <Text style={{ fontSize: 17, fontWeight: '700', color: t.heading }}>{a.title}</Text>
            <Text style={{ color: t.mutedStrong, lineHeight: 20 }}>{a.summary}</Text>
          </Pressable>
        ))}
      </View>
      <StillStuck />
    </View>
  );
}

export function HelpScreen({ slug, goTo }: { slug: string; goTo: (path: string) => void }) {
  return (
    <View style={{ maxWidth: 760, width: '100%', alignSelf: 'center' }}>
      {slug ? <Article key={slug} slug={slug} goTo={goTo} /> : <ArticleList goTo={goTo} />}
    </View>
  );
}
