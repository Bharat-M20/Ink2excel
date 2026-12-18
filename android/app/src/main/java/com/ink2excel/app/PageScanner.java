package com.ink2excel.app;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import ai.onnxruntime.OrtException;

/** Table and line segmentation over a bounded, upright grayscale image. */
final class PageScanner {
    interface Progress { void update(int completed, int total); }
    private final int w, h;
    private final byte[] gray;
    private final boolean[] ink;
    private final int[] rowInk, columnInk;

    PageScanner(int width, int height, int[] pixels) {
        w = width;
        h = height;
        gray = new byte[w*h];
        ink = new boolean[w*h];
        rowInk = new int[h];
        columnInk = new int[w];
        // Local background estimate handles uneven lighting on paper.
        int[] sums = new int[(w+1)*(h+1)];
        for (int y = 0; y < h; y++) {
            int sum = 0;
            for (int x = 0; x < w; x++) {
                int rgb = pixels[y*w+x];
                int v = (((rgb >> 16)&255)*77 + ((rgb >> 8)&255)*150 + (rgb&255)*29) >> 8;
                gray[y*w+x] = (byte) v;
                sum += v;
                sums[(y+1)*(w+1)+x+1] = sums[y*(w+1)+x+1] + sum;
            }
        }
        int r = Math.max(12, Math.min(w,h) / 32);
        for (int y = 0; y < h; y++) {
            int top = Math.max(0,y-r), bottom = Math.min(h,y+r+1);
            for (int x = 0; x < w; x++) {
                int left = Math.max(0,x-r), right = Math.min(w,x+r+1);
                int sum = sums[bottom*(w+1)+right] - sums[bottom*(w+1)+left]
                        - sums[top*(w+1)+right] + sums[top*(w+1)+left];
                int mean = sum / ((bottom-top)*(right-left));
                int value = gray[y*w+x]&255;
                if (value < mean - Math.max(18, mean/8)) {
                    ink[y*w+x] = true;
                    rowInk[y]++;
                    columnInk[x]++;
                }
            }
        }
    }

    /** Estimate a small camera tilt by maximizing the sharpness of horizontal projections. */
    double skew() {
        int stride = Math.max(1, w/450);
        int[] bins = new int[h+w+2];
        double best = 0, flat = 0, angle = 0;
        for (int k = -32; k <= 32; k++) {
            Arrays.fill(bins,0);
            double slope = Math.tan(Math.toRadians(k * .25));
            for (int x = 0; x < w; x += stride) {
                int shift = w/2 - (int) Math.round(slope*(x-w/2));
                for (int y = 0; y < h; y += 2)
                    if (ink[y*w+x]) bins[y+shift]++;
            }
            double score = 0;
            for (int count : bins) score += (double)count*count;
            if (k == 0) flat = score;
            if (score > best) { best = score; angle = k*.25; }
        }
        return best > flat * 1.12 ? angle : 0;
    }

    // Half-open bands of adjacent high occupancy, with small gaps bridged.
    private static List<int[]> bands(int[] counts, int minimum, int gap) {
        List<int[]> list = new ArrayList<>();
        int start = -1, end = -1;
        for (int i = 0; i < counts.length; i++) {
            if (counts[i] < minimum) continue;
            if (start < 0 || i-end > gap) {
                if (start >= 0) list.add(new int[]{start,end});
                start = i;
            }
            end = i+1;
        }
        if (start >= 0) list.add(new int[]{start,end});
        return list;
    }

    private static List<int[]> betweenRules(List<int[]> rules) {
        List<int[]> result = new ArrayList<>();
        for (int i = 1; i < rules.size(); i++) {
            int start = rules.get(i-1)[1]+2, end = rules.get(i)[0]-2;
            if (end-start >= 5) result.add(new int[]{start,end});
        }
        return result;
    }

    Sheet scan(LineReader reader, boolean notes, Progress progress) throws OrtException, InterruptedException {
        List<int[]> rows = betweenRules(bands(rowInk, Math.max(2,w*46/100), 4));
        List<int[]> cols = betweenRules(bands(columnInk, Math.max(2,h*43/100), 4));
        if (rows.isEmpty() || cols.isEmpty() || notes) {
            // Remove notebook ruling before projecting the remaining strokes.
            int[] yCount = new int[h], xCount = new int[w];
            for (int y = 0; y < h; y++) {
                for (int x = 0; x < w; x++) {
                    if (rowInk[y] > w*.60 || columnInk[x] > h*.65) {
                        ink[y*w+x] = false;
                        gray[y*w+x] = (byte)255;
                    } else if (ink[y*w+x]) {
                        yCount[y]++;
                        xCount[x]++;
                    }
                }
            }
            rows = bands(yCount, Math.max(2,w/400), Math.max(3,h/140));
            rows.removeIf(b -> b[1]-b[0]<4);
            if (rows.isEmpty()) throw new IllegalArgumentException("No writing found. Try a closer photo with better lighting.");
            int[] heights = rows.stream().mapToInt(b -> b[1]-b[0]).sorted().toArray();
            int gap = Math.max(8, heights[heights.length/2]);
            cols = notes ? new ArrayList<>(Arrays.asList(new int[]{0,w})) : bands(xCount, 2, gap);
            cols.removeIf(b -> b[1]-b[0]<3);
        }
        Sheet sheet = new Sheet(rows.size(), cols.size());
        int count = 0, found = 0;
        for (int i = 0; i < rows.size(); i++) {
            for (int j = 0; j < cols.size(); j++) {
                if (Thread.interrupted()) throw new InterruptedException();
                Sheet.Cell cell = sheet.rows.get(i).get(j);
                int[] y = rows.get(i), x = cols.get(j);
                cell.x = x[0]; cell.y = y[0];
                cell.width = x[1]-x[0]; cell.height = y[1]-y[0];
                recognize(cell, reader, x[0], y[0], x[1], y[1]);
                if (!cell.text.isEmpty()) found++;
                progress.update(++count, rows.size()*cols.size());
            }
        }
        if (found == 0) throw new IllegalArgumentException("Couldn’t read any text. Try a sharper photo or switch layout.");
        return sheet;
    }

    private void recognize(Sheet.Cell cell, LineReader reader, int x1, int y1, int x2, int y2)
            throws OrtException {
        // Ignore isolated camera noise but keep decimal points and thin strokes.
        int left = x2, right = x1, top = y2, bottom = y1, count = 0;
        for (int y = y1; y < y2; y++) {
            for (int x = x1; x < x2; x++) {
                int i = y*w+x;
                if (!ink[i]) continue;
                if (!(x>x1 && ink[i-1] || x+1<x2 && ink[i+1] ||
                      y>y1 && ink[i-w] || y+1<y2 && ink[i+w])) continue;
                left = Math.min(left,x); right = Math.max(right,x+1);
                top = Math.min(top,y); bottom = Math.max(bottom,y+1);
                count++;
            }
        }
        if (count < 10 || bottom-top < 3) { cell.review = count > 0; return; }
        int height = bottom-top;
        // Split long lines at the largest inter-word gap in the next reading window.
        if (right-left > 7*height) {
            int gap = 0, widest = 0, split = -1;
            for (int x = left + 3*height; x < left + 7*height; x++) {
                int dark = 0;
                for (int y = top; y < bottom; y++) if (ink[y*w+x]) dark++;
                gap = dark < 2 ? gap+1 : 0;
                if (gap > widest) { widest = gap; split = x-gap/2; }
            }
            if (widest >= Math.max(2,height/16)) {
                recognize(cell, reader, left, top, split, bottom);
                recognize(cell, reader, split, top, right, bottom);
                cell.review = true;
                return;
            }
        }
        reader.append(cell, gray, w, left, top, right-left, height,
                      Math.max(2, Math.round(height*.19f)));
    }
}
