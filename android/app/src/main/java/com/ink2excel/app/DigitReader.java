package com.ink2excel.app;

import java.nio.FloatBuffer;
import java.util.Collections;
import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

/** A second opinion for whole numbers with separated strokes. Never applied automatically. */
final class DigitReader {
    static String read(byte[] model, int[] pixels, int w, int h) throws OrtException {
        int[] hist = new int[256];
        for (int i = 0; i < pixels.length; i++) {
            int rgb = pixels[i];
            pixels[i] = (((rgb>>16)&255)*77 + ((rgb>>8)&255)*150 + (rgb&255)*29) >> 8;
            hist[pixels[i]]++;
        }
        int background = 255, lightPixels = 0;
        while (background > 0 && (lightPixels += hist[background]) < pixels.length*.35) background--;
        int[] counts = new int[w];
        int maxHeight = 0;
        for (int x = 0; x < w; x++) {
            for (int y = 0; y < h; y++) {
                int i = y*w+x;
                int darkness = Math.max(0,background-pixels[i]);
                pixels[i] = darkness > 36 ? darkness : 0;
                if (pixels[i] > 0) counts[x]++;
            }
            maxHeight = Math.max(maxHeight,counts[x]);
        }
        if (maxHeight<3) return "";
        OrtEnvironment env = OrtEnvironment.getEnvironment();
        StringBuilder result = new StringBuilder();
        try (OrtSession.SessionOptions options = new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(1);
            try (OrtSession session = env.createSession(model,options)) {
                int x=0;
                while (x<w) {
                    if (counts[x]==0) { x++; continue; }
                    int start=x, top=h, bottom=0, strongest=0;
                    while (x<w && counts[x]>0) {
                        for (int y=0;y<h;y++) {
                            int v=pixels[y*w+x];
                            if (v==0) continue;
                            top=Math.min(top,y);
                            bottom=Math.max(bottom,y+1);
                            strongest=Math.max(strongest,v);
                        }
                        x++;
                    }
                    int width=x-start, height=bottom-top;
                    // Reject decimal points, joined digits and overly wide blobs.
                    if (height < Math.max(4,maxHeight*.45) || width > height*1.3 || result.length()>=25) return "";
                    float scale=20f/Math.max(width,height);
                    float[] image = new float[28*28];
                    for (int j=0;j<28;j++) for (int i=0;i<28;i++) {
                        int sx=(int)Math.floor((i-13.5f)/scale+width*.5);
                        int sy=(int)Math.floor((j-13.5f)/scale+height*.5);
                        if (sx>=0 && sx<width && sy>=0 && sy<height)
                            image[j*28+i]=(float)pixels[(top+sy)*w+start+sx]/strongest;
                    }
                    // MNIST places the ink centroid at the image center, including for slanted strokes.
                    double mass=0, cx=0, cy=0;
                    for (int j=0;j<28;j++) for (int i=0;i<28;i++) {
                        float val=image[j*28+i];
                        mass+=val;
                        cx+=i*val;
                        cy+=j*val;
                    }
                    if (mass==0) return "";
                    int dx=(int)Math.round(13.5-cx/mass), dy=(int)Math.round(13.5-cy/mass);
                    float[] centered=new float[28*28];
                    for (int j=0;j<28;j++) for (int i=0;i<28;i++) {
                        if (i+dx>=0 && i+dx<28 && j+dy>=0 && j+dy<28)
                            centered[(j+dy)*28+i+dx]=image[j*28+i];
                    }
                    try (OnnxTensor input=OnnxTensor.createTensor(env,FloatBuffer.wrap(centered),new long[]{1,1,28,28});
                         OrtSession.Result output=session.run(Collections.singletonMap("digit",input))) {
                        float[] probabilities=((float[][])output.get(0).getValue())[0];
                        int best=0;
                        for (int k=1;k<10;k++) if (probabilities[k]>probabilities[best]) best=k;
                        if (probabilities[best]<.65f) return "";
                        result.append(best);
                    }
                }
            }
        }
        return result.toString();
    }
}
