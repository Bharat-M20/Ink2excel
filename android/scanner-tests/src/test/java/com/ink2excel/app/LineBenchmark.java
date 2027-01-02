package com.ink2excel.app;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import javax.imageio.ImageIO;

/** Compare a local set of labelled line images without logging their contents. */
public final class LineBenchmark {
    private static String normalize(String text) {
        return text.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]","");
    }

    private static int distance(String expected,String actual) {
        int[] d=new int[actual.length()+1];
        for (int j=0;j<d.length;j++) d[j]=j;
        for (int i=1;i<=expected.length();i++) {
            int diagonal=d[0];
            d[0]=i;
            for (int j=1;j<d.length;j++) {
                int old=d[j];
                int cost=expected.charAt(i-1)==actual.charAt(j-1) ? 0 : 1;
                d[j]=Math.min(diagonal+cost,1+Math.min(old,d[j-1]));
                diagonal=old;
            }
        }
        return d[actual.length()];
    }

    public static void main(String[] args) throws Exception {
        if (args.length!=1) throw new IllegalArgumentException("Pass -Plines=/absolute/path/to/lines.tsv");
        Path file=Path.of(args[0]).toAbsolutePath();
        Path assets=Path.of("../../ink2excel/resources/ocr");
        int count=0, errors=0, characters=0, unreadable=0;
        try (LineReader reader=new LineReader(Files.readAllBytes(assets.resolve("english.onnx")),
                Files.readString(assets.resolve("alphabet.txt")),Files.readString(assets.resolve("words.txt")))) {
            for (String row:Files.readAllLines(file)) {
                String[] fields=row.split("\\t",2);
                if (fields.length!=2) throw new IllegalArgumentException("Invalid line "+(count+1));
                String expected=normalize(fields[1]);
                var image=ImageIO.read(file.resolveSibling(fields[0]).toFile());
                if (image==null) throw new IllegalArgumentException("Unreadable image on line "+(count+1));
                int w=image.getWidth(),h=image.getHeight();
                StringBuilder text=new StringBuilder();
                try {
                    PageScanner scanner=new PageScanner(w,h,image.getRGB(0,0,w,h,null,0,w));
                    Sheet sheet=scanner.scan(reader,true,(n,total)->{});
                    for (var cells:sheet.rows) text.append(cells.get(0).text);
                } catch (IllegalArgumentException empty) {
                    unreadable++;
                }
                count++;
                characters+=expected.length();
                errors+=distance(expected,normalize(text.toString()));
            }
        }
        if (characters==0) throw new IllegalArgumentException("No reference characters");
        System.out.printf(Locale.ROOT,"%d lines, %d rejected, %d edits / %d characters, CER %.2f%%%n",
                count,unreadable,errors,characters,100.0*errors/characters);
    }
}
