package com.ink2excel.app;

import java.util.Arrays;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Bounded CTC prefix search for uncertain English words. No network or user history. */
final class WordDecoder {
    private static final Pattern WORD=Pattern.compile("(?<![\\p{L}0-9'-])[a-z]{3,22}(?![\\p{L}0-9'-])");
    private static final int LIMIT=32;
    private final String[] vocabulary;
    private final int[] labels=new int[26];

    WordDecoder(String[] alphabet,String[] vocabulary) {
        this.vocabulary=vocabulary;
        Arrays.fill(labels,-1);
        for (int i=0;i<alphabet.length;i++) {
            if (alphabet[i].length()!=1) continue;
            char c=alphabet[i].charAt(0);
            if (c>='a' && c<='z') labels[c-'a']=i+1;
        }
    }

    private boolean known(String s) {
        if (Arrays.binarySearch(vocabulary,s)>=0) return true;
        if (s.length()<4) return false;
        if (s.endsWith("s") && Arrays.binarySearch(vocabulary,s.substring(0,s.length()-1))>=0) return true;
        if (s.endsWith("ed") || s.endsWith("ing")) {
            String stem=s.substring(0,s.length()-(s.endsWith("ed") ? 2 : 3));
            return Arrays.binarySearch(vocabulary,stem)>=0 || Arrays.binarySearch(vocabulary,stem+"e")>=0;
        }
        return false;
    }

    // Keep paths ending in a blank separate so that repeated letters are possible.
    private static final class Prefix {
        final String text;
        double blank,letter;
        Prefix(String text) { this.text=text; }
        double mass() { return blank+letter; }
    }

    private static Prefix entry(Map<String,Prefix> map,String key) {
        Prefix prefix=map.get(key);
        if (prefix==null) { prefix=new Prefix(key); map.put(key,prefix); }
        return prefix;
    }

    private String candidate(String original,float[][] probabilities,int start,int end) {
        ArrayList<Prefix> active=new ArrayList<>();
        Prefix empty=new Prefix("");
        empty.blank=1;
        active.add(empty);
        int[] options=new int[26];
        for (int t=start;t<end;t++) {
            float[] p=probabilities[t];
            int count=0;
            for (int i=0;i<26;i++) if (labels[i]>0 && p[labels[i]]>=.025f) options[count++]=i;
            if (count==0 && p[0]>.98f) {
                for (Prefix prefix:active) {
                    prefix.blank=prefix.mass();
                    prefix.letter=0;
                }
                continue;
            }
            Map<String,Prefix> next=new HashMap<>();
            for (Prefix prefix:active) {
                String word=prefix.text;
                if (p[0]>.001f) entry(next,word).blank+=prefix.mass()*p[0];
                for (int i=0;i<count;i++) {
                    char c=(char)('a'+options[i]);
                    float probability=p[labels[options[i]]];
                    boolean repeat=!word.isEmpty() && word.charAt(word.length()-1)==c;
                    if (repeat) entry(next,word).letter+=prefix.letter*probability;
                    double weight=repeat ? prefix.blank : prefix.mass();
                    if (weight>0 && word.length()<original.length()+1)
                        entry(next,word+c).letter+=weight*probability;
                }
            }
            active=new ArrayList<>(next.values());
            if (active.isEmpty()) return original;
            active.sort((a,b)->Double.compare(b.mass(),a.mass()));
            if (active.size()>LIMIT) active.subList(LIMIT,active.size()).clear();
        }
        double floor=active.get(0).mass()*.08;
        for (Prefix prefix:active) {
            if (prefix.mass()<floor) break;
            if (prefix.text.length()>=Math.max(3,original.length()-1) && known(prefix.text)) return prefix.text;
        }
        return original;
    }

    String decode(String text,float[][] steps,int[] positions,int count) {
        if (vocabulary.length==0 || count!=text.length()) return text;
        Matcher matcher=WORD.matcher(text);
        StringBuilder out=new StringBuilder();
        int cursor=0;
        while (matcher.find()) {
            String word=matcher.group();
            if (known(word)) continue;
            int first=positions[matcher.start()], last=positions[matcher.end()-1];
            int end=matcher.end()==count ? steps.length : positions[matcher.end()];
            String best=candidate(word,steps,first,Math.min(last+4,end));
            out.append(text,cursor,matcher.start()).append(best);
            cursor=matcher.end();
        }
        return out.append(text,cursor,text.length()).toString();
    }
}
