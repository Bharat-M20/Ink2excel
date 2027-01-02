package com.ink2excel.app;

import java.math.BigDecimal;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;

/** Coordinates refer to the deskewed source shown in the review screen. */
final class Sheet {
    static final int MAX_CELLS = 600;
    static final class Cell {
        String text = "";
        String suggestion;
        String offlineText;
        boolean review;
        float score;
        List<String> alternatives;
        int x, y, width, height;
    }

    final List<List<Cell>> rows = new ArrayList<>();
    int columns;

    Sheet(int rowCount, int columns) {
        if (rowCount < 1 || columns < 1 || rowCount > MAX_CELLS / columns)
            throw new IllegalArgumentException("Crop to one table or a smaller section and try again.");
        this.columns = columns;
        for (int i = 0; i < rowCount; i++) addRow();
    }

    // Resolve near ties in an uncertain description using clear words in the
    // same column. Only consider words the model saw at this exact position.
    // Leave every such cell marked for review.
    void compareDescriptions() {
        for (int c=0;c<columns;c++) {
            Set<String> clear=new HashSet<>();
            for (int r=1;r<rows.size();r++) {
                Cell cell=rows.get(r).get(c);
                if (!cell.review) for (String word:cell.text.split(" "))
                    if (word.matches("[A-Za-z]{4,}")) clear.add(word.toLowerCase(Locale.ROOT));
            }
            for (List<Cell> row:rows) {
                Cell cell=row.get(c);
                if (cell.alternatives==null) continue;
                if (cell.review && cell.score<.9f) {
                    String[] chosen=cell.text.split(" ");
                    for (String line:cell.alternatives) {
                        String[] other=line.split(" ");
                        if (other.length!=chosen.length) continue;
                        for (int i=0;i<chosen.length;i++) {
                            String a=chosen[i].toLowerCase(Locale.ROOT), b=other[i].toLowerCase(Locale.ROOT);
                            if (!clear.contains(b) || clear.contains(a) || a.length()!=b.length()
                                    || !a.matches("[a-z]+")) continue;
                            int diff=0;
                            for (int k=0;k<a.length();k++) if (a.charAt(k)!=b.charAt(k)) diff++;
                            if (diff==1) chosen[i]=other[i];
                        }
                    }
                    cell.text=joinWords(chosen);
                }
                cell.alternatives=null;
            }
        }
    }

    private static String joinWords(String[] words) {
        StringBuilder text=new StringBuilder();
        for (String word:words) {
            if (text.length()>0) text.append(' ');
            text.append(word);
        }
        return text.toString();
    }

    static boolean amountHeading(String label) {
        return label.trim().matches("(?i)(amount|amt[.]?|net amount)( *((rs[.]?|inr|₹)|[(](rs[.]?|inr|₹)[)]))?");
    }

    // Permit explicit rupee prefixes and Indian or Western thousands groups.
    // The comparison never rewrites source cells or their Excel representation.
    static BigDecimal parseAmount(String raw) {
        String value=raw.trim().replaceFirst("(?i)^(₹|rs[.]?|inr) *","");
        if (!value.matches("-?([0-9]+|[1-9][0-9]{0,2}(,[0-9]{3})+|[1-9][0-9]?(,[0-9]{2})+,[0-9]{3})([.][0-9]+)?"))
            return null;
        return new BigDecimal(value.replace(",",""));
    }

    // Compare only a clearly labelled amount column with a final total.
    // Display any discrepancy without rewriting any of the recognised values.
    String checkTotal() {
        if (rows.size()<3) return "";
        List<Cell> last=rows.get(rows.size()-1);
        int amount=-1;
        boolean labelled=false;
        for (int c=0;c<columns;c++) {
            if (amountHeading(rows.get(0).get(c).text)) {
                if (amount>=0) return "";
                amount=c;
            }
            if (last.get(c).text.trim().matches("(?i)(grand +)?total[.]?")) labelled=true;
        }
        if (amount<0 || !labelled) return "";
        BigDecimal sum=BigDecimal.ZERO;
        for (int r=1;r<rows.size();r++) {
            String text=rows.get(r).get(amount).text.trim();
            BigDecimal value=parseAmount(text);
            if (value==null)
                return "Check "+Workbook.column(amount)+(r+1)+" before comparing the total.";
            if (r==rows.size()-1) {
                if (value.compareTo(sum)!=0)
                    return "Check amounts. They add to "+sum.toPlainString()+" but the total shows "+text+".";
                return "Amounts add up to "+text+". Check against the photo.";
            }
            sum=sum.add(value);
        }
        return "";
    }

    // Text actions always reflect confirmed edits, including empty internal columns.
    String plainText() {
        StringBuilder result=new StringBuilder();
        for (int r=0;r<rows.size();r++) {
            if (r>0) result.append('\n');
            for (int c=0;c<columns;c++) {
                if (c>0) result.append('\t');
                String value=rows.get(r).get(c).text;
                result.append(columns==1 ? value : value.replaceAll("[\r\n\t]+"," "));
            }
        }
        return result.toString();
    }

    void addRow() {
        List<Cell> row = new ArrayList<>();
        for (int i = 0; i < columns; i++) row.add(new Cell());
        rows.add(row);
    }

    void addColumn() {
        for (List<Cell> row : rows) row.add(new Cell());
        columns++;
    }
}
