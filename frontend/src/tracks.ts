export interface Track {
  id: string;
  title: string;
  artist_name: string;
  release_id: string | null;
}

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

export function readTracks(raw: unknown, limit = 8): Track[] {
  const list: Track[] = [];
  if (!Array.isArray(raw)) return list;
  for (const item of raw) {
    if (!item || typeof item.id !== 'string' || !uuid.test(item.id) ||
        typeof item.title !== 'string' || !item.title.trim() ||
        typeof item.artist_name !== 'string' || !item.artist_name.trim() ||
        list.some(t => t.id === item.id)) continue;
    const { id, title, artist_name, release_id } = item;
    list.push({ id, title, artist_name,
      release_id: typeof release_id === 'string' && uuid.test(release_id) ? release_id : null });
    if (list.length === limit) break;
  }
  return list;
}
