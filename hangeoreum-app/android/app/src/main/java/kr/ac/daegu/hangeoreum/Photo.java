package kr.ac.daegu.hangeoreum;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.ImageDecoder;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.net.Uri;
import android.os.Build;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;

final class Photo {
    private static final int MAX = 4 * 1024 * 1024;
    final Bitmap preview;
    final byte[] bytes;
    final String fixture;

    private Photo(Bitmap preview, byte[] bytes, String fixture) {
        this.preview = preview;
        this.bytes = bytes;
        this.fixture = fixture;
    }

    static Photo practice(Context context, String key) throws IOException {
        try (InputStream input = context.getAssets().open("synthetic/" + key + ".png")) {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buffer = new byte[8192];
            int count;
            while ((count = input.read(buffer)) != -1) {
                if (out.size() + count > MAX) throw new IOException("Practice photo size");
                out.write(buffer, 0, count);
            }
            byte[] data = out.toByteArray();
            Bitmap bitmap = BitmapFactory.decodeByteArray(data, 0, data.length);
            if (bitmap == null) throw new IOException("Practice photo format");
            return new Photo(bitmap, data, key);
        }
    }

    static Photo selected(Context context, Uri uri) throws IOException {
        Bitmap image;
        if (Build.VERSION.SDK_INT >= 28) {
            image = ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.getContentResolver(), uri),
                    (decoder, info, src) -> {
                        int width = info.getSize().getWidth(), height = info.getSize().getHeight();
                        double scale = Math.min(1, Math.min(1600.0 / width, 1800.0 / height));
                        decoder.setTargetSize(Math.max(1, (int) (width * scale)),
                                Math.max(1, (int) (height * scale)));
                        decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
                    });
        } else {
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inJustDecodeBounds = true;
            try (InputStream in = context.getContentResolver().openInputStream(uri)) {
                BitmapFactory.decodeStream(in, null, opts);
            }
            if (opts.outWidth < 32 || opts.outHeight < 32) throw new IOException("Photo format");
            opts.inSampleSize = 1;
            while (opts.outWidth / opts.inSampleSize > 1600 || opts.outHeight / opts.inSampleSize > 1800) {
                opts.inSampleSize *= 2;
            }
            opts.inJustDecodeBounds = false;
            try (InputStream in = context.getContentResolver().openInputStream(uri)) {
                image = BitmapFactory.decodeStream(in, null, opts);
            }
            if (image == null) throw new IOException("Photo format");
            try (InputStream in = context.getContentResolver().openInputStream(uri)) {
                if (in != null) {
                    ExifInterface exif = new ExifInterface(in);
                    Matrix matrix = new Matrix();
                    int rotation = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
                    if (rotation == 2 || rotation == 5 || rotation == 7) matrix.setScale(-1, 1);
                    if (rotation == 3) matrix.postRotate(180);
                    if (rotation == 4) matrix.setScale(1, -1);
                    if (rotation == 5 || rotation == 8) matrix.postRotate(270);
                    if (rotation == 6 || rotation == 7) matrix.postRotate(90);
                    if (!matrix.isIdentity()) {
                        image = Bitmap.createBitmap(image, 0, 0, image.getWidth(), image.getHeight(), matrix, true);
                    }
                }
            } catch (IOException ignored) { /* Some PNG files do not contain EXIF. */ }
        }
        if (image.getWidth() < 32 || image.getHeight() < 32) throw new IOException("Photo size");
        ByteArrayOutputStream encoded = new ByteArrayOutputStream();
        if (!image.compress(Bitmap.CompressFormat.JPEG, 91, encoded) || encoded.size() > MAX) {
            throw new IOException("Photo size");
        }
        return new Photo(image, encoded.toByteArray(), null);
    }
}
