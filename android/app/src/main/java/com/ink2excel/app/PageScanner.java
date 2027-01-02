package com.ink2excel.app;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import ai.onnxruntime.OrtException;

/** Table and line segmentation over a bounded, upright grayscale image. */
final class PageScanner {
    interface Progress { void update(int completed, int total); }
    private final int w, h;
    private final byte[] gray, contrast, pen, weak;
    private FormGrid form;
    private boolean checkedForm, readingNotes;
    private String formHeading;
    private boolean amount;
    private final boolean[] ink;
    private final int[] rowInk, columnInk;

    PageScanner(int width, int height, int[] pixels) {
        w = width;
        h = height;
        gray = new byte[w*h];
        contrast = new byte[w*h];
        pen = new byte[w*h];
        weak = new byte[w*h];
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
                int rgb=pixels[y*w+x], red=(rgb>>16)&255;
                int blueContrast=(rgb&255)+((rgb>>8)&255)-2*red;
                int darkness=Math.max(0,Math.min(255,(mean-value-12)*5/2));
                contrast[y*w+x]=(byte)darkness;
                pen[y*w+x]=(byte)Math.min(darkness,Math.max(0,(blueContrast-30)*16));
                weak[y*w+x]=(byte)Math.min(darkness,Math.max(0,(blueContrast-10)*14));
                if (value < mean - Math.max(18, mean/8)) {
                    ink[y*w+x] = true;
                    rowInk[y]++;
                    columnInk[x]++;
                }
            }
        }
    }

    // Compression mixes the colour of a pen stroke with the line underneath.
    // Restore weak colours only within a small neighbourhood of known blue ink.
    private byte[] restoreCrossings(int radius) {
        byte[] restored=pen.clone();
        for (int y=0;y<h;y++) for (int x=0;x<w;x++) {
            int i=y*w+x, best=pen[i]&255, limit=weak[i]&255;
            if (limit<=best) continue;
            for (int ny=Math.max(0,y-radius);ny<=Math.min(h-1,y+radius) && best<limit;ny++)
                for (int nx=Math.max(0,x-radius);nx<=Math.min(w-1,x+radius);nx++)
                    best=Math.max(best,pen[ny*w+nx]&255);
            restored[i]=(byte)Math.min(limit,best);
        }
        return restored;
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

    boolean hasForm() {
        if (!checkedForm) {
            form=FormGrid.find(w,h,ink);
            checkedForm=true;
            if (form!=null) {
                // Keep the original high-resolution crops for genuinely straight grids.
                int straightRows=bands(rowInk,Math.max(2,w*46/100),4).size();
                int straightCols=bands(columnInk,Math.max(2,h*43/100),4).size();
                if (straightRows==form.horizontal.size() && straightCols==form.vertical.size())
                    form=null;
            }
        }
        return form!=null;
    }

    private static String headingFor(Sheet sheet,int column,boolean colored) {
        String heading=sheet.rows.get(0).get(column).text;
        return colored || LineReader.isDescription(heading) || LineReader.isCount(heading) ? heading : null;
    }

    private Sheet scanForm(LineReader reader, Progress progress) throws OrtException, InterruptedException {
        int rows=form.horizontal.size()-1, cols=form.vertical.size()-1;
        Sheet sheet=new Sheet(rows,cols);
        byte[] restored=restoreCrossings(Math.max(1,Math.min(w,h)/400)), wider=null;
        int populated=0;
        for (int r=0;r<rows;r++) {
            for (int c=0;c<cols;c++) {
                if (Thread.interrupted()) throw new InterruptedException();
                Sheet.Cell cell=sheet.rows.get(r).get(c);
                int end=c+1;
                if (r==0) {
                    while (end<cols && !form.headerDivider(end,ink)) end++;
                }
                FormGrid.Region crop=form.crop(r,c,end,contrast,restored,cell);
                if (crop!=null) {
                    PageScanner region=new PageScanner(crop.width,crop.height,crop.pixels);
                    if (r>0) {
                        region.formHeading=headingFor(sheet,c,crop.blue);
                        region.amount=Sheet.amountHeading(sheet.rows.get(0).get(c).text);
                    }
                    region.recognize(cell,reader,0,0,crop.width,crop.height);
                    // If a joined word remains unclear, try recovering wider
                    // strokes. Keep this out of the numeric columns.
                    if (crop.blue && cell.alternatives!=null && cell.score<.78f) {
                        if (wider==null) wider=restoreCrossings(Math.max(2,Math.round(Math.min(w,h)*.005f)));
                        Sheet.Cell second=new Sheet.Cell();
                        FormGrid.Region retry=form.crop(r,c,end,contrast,wider,second);
                        if (retry!=null && retry.blue) {
                            PageScanner next=new PageScanner(retry.width,retry.height,retry.pixels);
                            next.formHeading=region.formHeading;
                            next.recognize(second,reader,0,0,retry.width,retry.height);
                            if (second.score>cell.score && !second.text.isEmpty()) {
                                cell.text=second.text;
                                cell.score=second.score;
                                cell.review=true;
                            }
                        }
                    }
                    if (!cell.text.isEmpty()) populated++;
                }
                c=end-1;
                progress.update(r*cols+c+1,rows*cols);
            }
        }
        if (populated<2)
            throw new IllegalArgumentException("The grid was visible but I couldn’t read the entries. Try a closer photo.");
        // Blank template rows are common on forms. Preserve internal blank columns
        // so that numeric amounts never slide into an unused rate column.
        sheet.rows.removeIf(row->row.stream().allMatch(cell->cell.text.isEmpty() && !cell.review));
        while (sheet.columns>1 && sheet.rows.stream().allMatch(row -> {
            Sheet.Cell last=row.get(row.size()-1);
            return last.text.isEmpty() && !last.review;
        })) {
            for (List<Sheet.Cell> row:sheet.rows) row.remove(sheet.columns-1);
            sheet.columns--;
        }
        sheet.compareDescriptions();
        return sheet;
    }

    Sheet scan(LineReader reader, boolean notes, Progress progress) throws OrtException, InterruptedException {
        readingNotes=notes;
        if (!notes && hasForm()) return scanForm(reader,progress);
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
                amount=!notes && i>0 && Sheet.amountHeading(sheet.rows.get(0).get(j).text);
                formHeading=!notes && i>0 ? headingFor(sheet,j,false) : null;
                recognize(cell, reader, x[0], y[0], x[1], y[1]);
                if (!cell.text.isEmpty()) found++;
                progress.update(++count, rows.size()*cols.size());
            }
        }
        if (found == 0) throw new IllegalArgumentException("Couldn’t read any text. Try a sharper photo or switch layout.");
        if (!notes) sheet.compareDescriptions();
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
        if (formHeading!=null && right-left<=height*14) {
            reader.readField(cell,gray,w,left,top,right-left,height,formHeading);
            if (amount) reader.verifyAmount(cell,gray,w,left,top,right-left,height);
            return;
        }
        // Split long lines at the largest inter-word gap in the next reading window.
        if (!amount && right-left > 7*height) {
            int gap = 0, widest = 0, split = -1;
            for (int x = left + 3*height; x < left + 7*height; x++) {
                int dark = 0;
                for (int y = top; y < bottom; y++) if (ink[y*w+x]) dark++;
                gap = dark < 2 ? gap+1 : 0;
                if (gap > widest) { widest = gap; split = x-gap/2; }
            }
            if (widest >= Math.max(2,height/16)) {
                formHeading=null;
                recognize(cell, reader, left, top, split, bottom);
                recognize(cell, reader, split, top, right, bottom);
                cell.review = true;
                return;
            }
        }
        if (readingNotes) reader.appendNote(cell,gray,w,left,top,right-left,height);
        else reader.append(cell, gray, w, left, top, right-left, height,
                      Math.max(2, Math.round(height*.19f)));
        if (amount) reader.verifyAmount(cell,gray,w,left,top,right-left,height);
    }
}
