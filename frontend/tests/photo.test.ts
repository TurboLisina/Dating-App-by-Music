import { describe, expect, it } from 'vitest';
import { phonePhotoSize, preparePhoto } from '../src/registration/photo';

describe('phone photo preparation', () => {
  it('preserves aspect ratio and does not upscale small photos', () => {
    expect(phonePhotoSize(3000, 4000)).toEqual({width: 1200, height: 1600});
    expect(phonePhotoSize(4000, 3000)).toEqual({width: 1600, height: 1200});
    expect(phonePhotoSize(300, 400)).toEqual({width: 300, height: 400});
  });
  it('preserves valid files', async () => {
    const file = new File(['mock'], 'photo.jpg', {type: 'image/jpeg'});
    expect(await preparePhoto(file)).toBe(file);
  });
  it('rejects unsupported formats and oversized non-JPEG files', async () => {
    await expect(preparePhoto(new File(['mock'], 'photo.gif', {type: 'image/gif'}))).rejects.toThrow();
    await expect(preparePhoto(new File([new Uint8Array(4 * 1024 * 1024 + 1)], 'photo.png', {type: 'image/png'}))).rejects.toThrow();
  });
});
