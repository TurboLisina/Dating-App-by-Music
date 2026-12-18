import { MAX_PHOTO_BYTES, photoError } from './model';

// Телефон может выдать JPEG значительно больше лимита HTTP-запроса.
// Оригинал не изменяется; подготовка происходит только в памяти устройства.
export function phonePhotoSize(width: number, height: number) {
  const scale = Math.min(1, 1600 / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export async function preparePhoto(file: File): Promise<File> {
  const error = photoError(file);
  if (!error) return file;
  if (file.type !== 'image/jpeg' || file.size <= MAX_PHOTO_BYTES || file.size > 24 * 1024 * 1024 ||
      typeof createImageBitmap !== 'function') throw new Error(error);
  try {
    const bitmap = await createImageBitmap(file);
    try {
      if (bitmap.width * bitmap.height > 64_000_000) throw new Error('Dimensions');
      const canvas = document.createElement('canvas');
      const size = phonePhotoSize(bitmap.width, bitmap.height);
      canvas.width = size.width;
      canvas.height = size.height;
      const ctx = canvas.getContext('2d');
      if (!ctx) throw new Error('Canvas');
      ctx.drawImage(bitmap, 0, 0, size.width, size.height);
      const blob = await new Promise<Blob | null>(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.86));
      if (!blob || photoError(blob)) throw new Error('Encoding');
      return new File([blob], 'photo.jpg', { type: blob.type });
    } finally { bitmap.close(); }
  } catch { throw new Error(error); }
}
