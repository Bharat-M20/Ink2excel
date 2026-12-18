package com.ink2excel.app;

import java.nio.FloatBuffer;
import java.util.Collections;
import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

/** PP-OCRv5 English recognition. No network or device-specific accelerator is required. */
final class LineReader implements AutoCloseable {
    private final OrtEnvironment env = OrtEnvironment.getEnvironment();
    private final OrtSession session;
    private final String[] alphabet;
    private final String input;

    LineReader(byte[] model, String dictionary) throws OrtException {
        try (OrtSession.SessionOptions opts = new OrtSession.SessionOptions()) {
            opts.setIntraOpNumThreads(2);
            session = env.createSession(model, opts);
        }
        input = session.getInputNames().iterator().next();
        alphabet = dictionary.split("\r?\n");
    }

    @Override public void close() throws OrtException { session.close(); }

    private static float sample(byte[] gray, int stride, int left, int top,
                                int width, int height, int x, int y) {
        if (x < 0 || y < 0 || x >= width || y >= height) return 255;
        return gray[(top + y) * stride + left + x] & 255;
    }

    // Bilinear resampling to 48px height with a white margin around the ink.
    void append(Sheet.Cell cell, byte[] gray, int stride, int left, int top,
                int width, int height, int margin) throws OrtException {
        float scale = (height + 2 * margin) / 48f;
        int scaled = Math.max(1, Math.min(960, Math.round((width + 2 * margin) / scale)));
        int padded = Math.max(320, scaled);
        int plane = padded * 48;
        float[] tensor = new float[3 * plane];
        for (int y = 0; y < 48; y++) {
            float fy = (y + .5f) * scale - margin - .5f;
            int iy = (int) Math.floor(fy);
            float dy = fy - iy;
            for (int x = 0; x < scaled; x++) {
                float fx = (x + .5f) * (width + 2 * margin) / scaled - margin - .5f;
                int ix = (int) Math.floor(fx);
                float dx = fx - ix;
                float a = sample(gray, stride, left, top, width, height, ix, iy);
                float b = sample(gray, stride, left, top, width, height, ix+1, iy);
                float c = sample(gray, stride, left, top, width, height, ix, iy+1);
                float d = sample(gray, stride, left, top, width, height, ix+1, iy+1);
                tensor[y*padded+x] = ((a+(b-a)*dx)*(1-dy) + (c+(d-c)*dx)*dy) / 127.5f - 1;
            }
        }
        System.arraycopy(tensor, 0, tensor, plane, plane);
        System.arraycopy(tensor, 0, tensor, 2*plane, plane);
        try (OnnxTensor t = OnnxTensor.createTensor(env, FloatBuffer.wrap(tensor),
                                                     new long[]{1,3,48,padded});
             OrtSession.Result prediction = session.run(Collections.singletonMap(input, t))) {
            float[][] steps = ((float[][][]) prediction.get(0).getValue())[0];
            StringBuilder text = new StringBuilder();
            int previous = 0, count = 0;
            float total = 0;
            for (float[] scores : steps) {
                int best = 0;
                for (int k = 1; k < scores.length; k++)
                    if (scores[k] > scores[best]) best = k;
                if (best != 0 && best != previous) {
                    text.append(best == alphabet.length + 1 ? " " : alphabet[best-1]);
                    count++;
                    total += scores[best];
                    if (scores[best] < .65f) cell.review = true;
                }
                previous = best;
            }
            String part = text.toString().trim();
            if (part.isEmpty() || total < .90f * count) cell.review = true;
            if (!part.isEmpty()) cell.text += (cell.text.isEmpty() ? "" : " ") + part;
        }
    }
}
