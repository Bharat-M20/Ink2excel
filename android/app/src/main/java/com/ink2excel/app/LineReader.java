package com.ink2excel.app;

import java.nio.FloatBuffer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Locale;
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
    private final String[] words;
    private final WordDecoder decoder;
    private final byte[] digitModel;
    private DigitReader digits;

    LineReader(byte[] model, String dictionary) throws OrtException {
        this(model,dictionary,"");
    }

    LineReader(byte[] model,String dictionary,String vocabulary) throws OrtException {
        this(model,dictionary,vocabulary,null);
    }

    LineReader(byte[] model,String dictionary,String vocabulary,byte[] digitModel) throws OrtException {
        this.digitModel=digitModel;
        words=vocabulary.isEmpty() ? new String[0] : vocabulary.split("\n");
        try (OrtSession.SessionOptions opts = new OrtSession.SessionOptions()) {
            opts.setIntraOpNumThreads(2);
            session = env.createSession(model, opts);
        }
        input = session.getInputNames().iterator().next();
        alphabet = dictionary.split("\r?\n");
        decoder=new WordDecoder(alphabet,words);
    }

    @Override public void close() throws OrtException {
        try { if (digits!=null) digits.close(); }
        finally { session.close(); }
    }

    // Compare a separate digit classifier against the text model. A disagreement
    // is a review suggestion only. Never discard a sign or decimal separator.
    void verifyAmount(Sheet.Cell cell,byte[] gray,int stride,int x,int y,int w,int h) throws OrtException {
        if (Sheet.parseAmount(cell.text)==null) cell.review=true;
        if (digitModel==null || w*h>250000 || !cell.text.matches("[0-9a-zA-Z|! ]{1,18}")) return;
        int border=Math.max(3,h/5);
        int width=w+2*border, height=h+2*border;
        if ((long)width*height>500000) return;
        int[] pixels=new int[width*height];
        Arrays.fill(pixels,0xffffff);
        for (int row=0;row<h;row++) for (int col=0;col<w;col++)
            pixels[(border+row)*width+border+col]=(gray[(y+row)*stride+x+col]&255)*0x010101;
        if (digits==null) digits=new DigitReader(digitModel);
        String alternative=digits.infer(pixels,width,height,.90f);
        if (!cell.text.matches("[0-9]+")) cell.review=true;
        if (!alternative.isEmpty() && !alternative.equals(cell.text)) {
            cell.suggestion=alternative;
            cell.review=true;
        }
    }

    private static float sample(byte[] gray, int stride, int left, int top,
                                int width, int height, int x, int y) {
        if (x < 0 || y < 0 || x >= width || y >= height) return 255;
        return gray[(top + y) * stride + left + x] & 255;
    }

    private static final class Reading {
        String text;
        float score;
        boolean review;
    }

    // Rank the visual readings without inserting dictionary words.
    // Use this only for prose and labelled descriptions.
    private void checkWords(Reading result) {
        if (words.length==0) return;
        for (String token:result.text.split(" ")) {
            if (!token.matches("[A-Za-z][a-z]{2,}")) continue;
            if (Arrays.binarySearch(words,token.toLowerCase(Locale.ROOT))<0) {
                result.score-=.14f;
                result.review=true;
            }
        }
    }

    void append(Sheet.Cell cell, byte[] gray, int stride, int left, int top,
                int width, int height, int margin) throws OrtException {
        Reading result=read(gray,stride,left,top,width,height,margin,1,false,false);
        if (result.review) cell.review=true;
        if (!result.text.isEmpty()) cell.text+=(cell.text.isEmpty() ? "" : " ")+result.text;
    }

    // Re-read uncertain prose with more room for ascenders and descenders.
    // A recognised digit or code must never be changed by the word list.
    void appendNote(Sheet.Cell cell, byte[] gray, int stride, int left, int top,
                    int width, int height) throws OrtException {
        Reading best=read(gray,stride,left,top,width,height,Math.max(2,Math.round(height*.19f)),1,true,false);
        boolean disputed=false;
        if (best.review && !hasDigit(best.text)) {
            for (float padding:new float[]{.10f,.29f}) {
                int pad=Math.max(2,Math.round(height*padding));
                Reading other=read(gray,stride,left,top,width,height,pad,1,true,false);
                if (hasDigit(other.text) || other.text.isEmpty()) continue;
                if (!best.text.equalsIgnoreCase(other.text)) disputed=true;
                if (other.score>best.score && other.text.length()>=best.text.length()*.8f) best=other;
            }
        }
        if (best.review || disputed) cell.review=true;
        if (!best.text.isEmpty()) cell.text+=(cell.text.isEmpty() ? "" : " ")+best.text;
    }

    private static boolean hasDigit(String text) {
        for (int i=0;i<text.length();i++) if (Character.isDigit(text.charAt(i))) return true;
        return false;
    }

    static boolean isDescription(String heading) {
        return heading.trim().matches("(?i)description|particulars|items?|details|item (description|name)|description of (goods|work)|product( name)?|services?");
    }

    static boolean isCount(String heading) {
        return heading.trim().matches("(?i)qty[.]?|quantity|no[.]?|s(l|r)?[.]? *no[.]?|#");
    }

    void readField(Sheet.Cell cell, byte[] gray, int stride, int left, int top, int width, int height,
                   String heading) throws OrtException {
        boolean description=isDescription(heading);
        boolean count=isCount(heading);
        int margin=Math.max(2,Math.round(height*.25f));
        Reading best=read(gray,stride,left,top,width,height,margin,1,description,false);
        boolean disputed=false;
        if (description && (best.review || best.score<.97f)) {
            cell.alternatives=new ArrayList<>();
            cell.alternatives.add(best.text);
            // Handwriting can be narrow, broad or joined. Compare readings at
            // two more aspect ratios. Flag differences for a human to review.
            for (float squeeze:new float[]{1f,.72f}) {
                int pad=Math.max(2,Math.round(height*(squeeze==1 ? .10f : .30f)));
                Reading other=read(gray,stride,left,top,width,height,pad,squeeze,true,false);
                cell.alternatives.add(other.text);
                if (!other.text.equalsIgnoreCase(best.text)) disputed=true;
                if (other.score>best.score) best=other;
            }
        } else if (count && !best.text.matches("[0-9]+([.,][0-9]+)?") && width<height*4) {
            // A detached dot after a list number is common. Keep decimal
            // fractions and signs. Never fill numbers from a row's position.
            int end=width;
            for (int x=width-1;x>=0;x--) {
                boolean occupied=false;
                for (int y=0;y<height;y++)
                    if ((gray[(top+y)*stride+left+x]&255)<210) { occupied=true; break; }
                if (!occupied && x<width-1) {
                    int min=height,max=-1;
                    for (int i=x+1;i<width;i++) for (int y=0;y<height;y++)
                        if ((gray[(top+y)*stride+left+i]&255)<210) {
                            min=Math.min(min,y); max=Math.max(max,y);
                        }
                    if (max>=0 && max-min<height*.45f && width-x<height*.6f) {
                        end=x;
                        while (end>0) {
                            int ink=0;
                            for (int y=0;y<height;y++)
                                if ((gray[(top+y)*stride+left+end-1]&255)<210) ink++;
                            if (ink>0) break;
                            end--;
                        }
                    }
                    break;
                }
            }
            if (end>0 && best.text.matches("[A-Za-z0-9!|]*[ .:'·,–-]*")) {
                Reading other=read(gray,stride,left,top,end,height,Math.round(height*.30f),.72f,false,true);
                if (other.text.matches("[0-9]+")) {
                    best=other;
                    disputed=true;
                }
            }
        }
        cell.score=best.score;
        cell.text=best.text;
        cell.review=disputed || best.review;
    }

    // Bilinear resampling to 48px height with a white margin around the ink.
    private Reading read(byte[] gray, int stride, int left, int top, int width, int height,
                         int margin, float squeeze, boolean description, boolean digits) throws OrtException {
        float scale = (height + 2 * margin) / 48f;
        int scaled = Math.max(1, Math.min(960, Math.round((width*squeeze + 2 * margin) / scale)));
        int padded = Math.max(320, scaled);
        int plane = padded * 48;
        float[] tensor = new float[3 * plane];
        for (int y = 0; y < 48; y++) {
            float fy = (y + .5f) * scale - margin - .5f;
            int iy = (int) Math.floor(fy);
            float dy = fy - iy;
            for (int x = 0; x < scaled; x++) {
                float fx = ((x + .5f) * (width*squeeze + 2 * margin) / scaled - margin) / squeeze - .5f;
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
            Reading result=new Reading();
            int previous = 0, count = 0;
            float total = 0;
            int[] positions=new int[steps.length];
            for (int step=0;step<steps.length;step++) {
                float[] scores=steps[step];
                int best = 0;
                for (int k = 1; k < scores.length; k++)
                    if (scores[k] > scores[best]) best = k;
                if (digits && best>0 && best<=alphabet.length && alphabet[best-1].matches("[A-Za-z!|]")) {
                    int digit=0;
                    for (int k=1;k<=alphabet.length;k++)
                        if (scores[k]>.15f && (digit==0 || scores[k]>scores[digit])
                                && alphabet[k-1].matches("[0-9]")) digit=k;
                    if (digit!=0) best=digit;
                }
                if (best != 0 && best != previous) {
                    text.append(best == alphabet.length + 1 ? " " : alphabet[best-1]);
                    positions[count++]=step;
                    total += scores[best];
                    if (scores[best] < .65f) result.review = true;
                }
                previous = best;
            }
            result.text=text.toString();
            result.score=count==0 ? 0 : total/count;
            if (description) {
                String visual=decoder.decode(result.text,steps,positions,count);
                if (!visual.equals(result.text)) {
                    result.review=true;
                    result.text=visual;
                }
                checkWords(result);
            }
            result.text=result.text.trim();
            if (result.text.isEmpty() || result.score<.90f) result.review=true;
            return result;
        }
    }
}
