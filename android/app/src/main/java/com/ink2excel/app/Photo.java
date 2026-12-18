package com.ink2excel.app;

import android.content.ContentResolver;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.net.Uri;
import androidx.exifinterface.media.ExifInterface;
import java.io.IOException;
import java.io.InputStream;

/** Decode at a bounded resolution, including photos with mirrored EXIF orientation. */
final class Photo {
    private static final int LIMIT = 2000;

    static Bitmap read(ContentResolver resolver, Uri uri) throws IOException {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        try (InputStream in = resolver.openInputStream(uri)) {
            BitmapFactory.decodeStream(in, null, options);
        }
        int longest = Math.max(options.outWidth, options.outHeight);
        if (longest < 50) throw new IOException("Unreadable photo");
        options.inJustDecodeBounds = false;
        options.inSampleSize = 1;
        while (longest / options.inSampleSize > LIMIT * 1.4) options.inSampleSize *= 2;
        Bitmap bitmap;
        try (InputStream in = resolver.openInputStream(uri)) {
            bitmap = BitmapFactory.decodeStream(in, null, options);
        }
        if (bitmap == null) throw new IOException("Photo decoding failed");
        Matrix matrix = new Matrix();
        try (InputStream in = resolver.openInputStream(uri)) {
            if (in != null) {
                ExifInterface exif = new ExifInterface(in);
                if (exif.isFlipped()) matrix.setScale(-1,1);
                matrix.postRotate(exif.getRotationDegrees());
            }
        } catch (IOException ignored) {
            // Some valid images have no readable metadata.
        }
        float scale = Math.min(1f, (float)LIMIT / Math.max(bitmap.getWidth(),bitmap.getHeight()));
        matrix.postScale(scale,scale);
        if (matrix.isIdentity() && !bitmap.hasAlpha()) return bitmap;
        return transform(bitmap, matrix);
    }

    static Bitmap rotate(Bitmap image, float angle) {
        Matrix matrix = new Matrix();
        matrix.setRotate(angle);
        return transform(image, matrix);
    }

    private static Bitmap transform(Bitmap image, Matrix matrix) {
        Bitmap transformed = Bitmap.createBitmap(image,0,0,image.getWidth(),image.getHeight(),matrix,true);
        if (!transformed.hasAlpha()) return transformed;
        Bitmap white = Bitmap.createBitmap(transformed.getWidth(),transformed.getHeight(),Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(white);
        canvas.drawColor(Color.WHITE);
        canvas.drawBitmap(transformed,0,0,null);
        return white;
    }

    static PageScanner scanner(Bitmap image) {
        int w = image.getWidth(), h = image.getHeight();
        int[] pixels = new int[w*h];
        image.getPixels(pixels,0,w,0,0,w,h);
        return new PageScanner(w,h,pixels);
    }
}
