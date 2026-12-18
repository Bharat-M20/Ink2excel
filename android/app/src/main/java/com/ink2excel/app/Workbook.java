package com.ink2excel.app;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** A single-sheet Office Open XML workbook. User text is always literal, never a formula. */
final class Workbook {
    static final String MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
    private static final String MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
    private static final String REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
    private static final String RELS = "http://schemas.openxmlformats.org/package/2006/relationships";
    private static final String TYPES = "application/vnd.openxmlformats-officedocument.spreadsheetml.";

    static String column(int n) {
        String result = "";
        do {
            result = (char)('A'+n%26) + result;
            n = n/26 - 1;
        } while (n >= 0);
        return result;
    }

    private static String escaped(String text) {
        return text.replaceAll("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F\\uFFFE\\uFFFF]", "")
                .replace("&","&amp;").replace("<","&lt;").replace(">","&gt;");
    }

    private static void entry(ZipOutputStream zip, String name, String xml) throws IOException {
        zip.putNextEntry(new ZipEntry(name));
        zip.write(xml.getBytes(StandardCharsets.UTF_8));
        zip.closeEntry();
    }

    private static String styles() {
        StringBuilder s = new StringBuilder("<styleSheet xmlns='"+MAIN+"'>"
                +"<fonts count='2'><font><sz val='11'/><name val='Calibri'/></font>"
                +"<font><b/><sz val='11'/><name val='Calibri'/></font></fonts>"
                +"<fills count='4'><fill><patternFill patternType='none'/></fill>"
                +"<fill><patternFill patternType='gray125'/></fill>"
                +"<fill><patternFill patternType='solid'><fgColor rgb='FFD6F1EB'/></patternFill></fill>"
                +"<fill><patternFill patternType='solid'><fgColor rgb='FFFFE5A9'/></patternFill></fill></fills>"
                +"<borders count='1'><border/></borders>"
                +"<cellStyleXfs count='1'><xf numFmtId='0' fontId='0' fillId='0' borderId='0'/></cellStyleXfs>"
                +"<cellXfs count='6'>");
        for (int i=0; i<6; i++) {
            int fill = new int[]{0,2,3}[i%3];
            s.append("<xf xfId='0' borderId='0' applyFill='1' applyFont='1' applyNumberFormat='1' fontId='")
             .append(fill==2 ? 1 : 0).append("' fillId='").append(fill)
             .append("' numFmtId='").append(i>=3 ? 2 : 0).append("'/>");
        }
        return s.append("</cellXfs><cellStyles count='1'><cellStyle name='Normal' xfId='0' builtinId='0'/>"
                +"</cellStyles></styleSheet>").toString();
    }

    static void write(OutputStream out, Sheet sheet, boolean notes) throws IOException {
        try (ZipOutputStream zip = new ZipOutputStream(out)) {
            entry(zip,"[Content_Types].xml",
                "<Types xmlns='http://schemas.openxmlformats.org/package/2006/content-types'>"
                +"<Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/>"
                +"<Default Extension='xml' ContentType='application/xml'/>"
                +"<Override PartName='/xl/workbook.xml' ContentType='"+TYPES+"sheet.main+xml'/>"
                +"<Override PartName='/xl/styles.xml' ContentType='"+TYPES+"styles+xml'/>"
                +"<Override PartName='/xl/worksheets/sheet1.xml' ContentType='"+TYPES+"worksheet+xml'/></Types>");
            entry(zip,"_rels/.rels","<Relationships xmlns='"+RELS+"'>"
                +"<Relationship Id='r1' Type='"+REL+"/officeDocument' Target='xl/workbook.xml'/></Relationships>");
            entry(zip,"xl/workbook.xml","<workbook xmlns='"+MAIN+"' xmlns:r='"+REL+"'>"
                +"<sheets><sheet name='Ink2Excel' sheetId='1' r:id='r1'/></sheets></workbook>");
            entry(zip,"xl/_rels/workbook.xml.rels","<Relationships xmlns='"+RELS+"'>"
                +"<Relationship Id='r1' Type='"+REL+"/worksheet' Target='worksheets/sheet1.xml'/>"
                +"<Relationship Id='r2' Type='"+REL+"/styles' Target='styles.xml'/></Relationships>");
            entry(zip,"xl/styles.xml",styles());
            StringBuilder xml = new StringBuilder("<worksheet xmlns='"+MAIN+"'><cols>");
            for (int c=0; c<sheet.columns; c++) {
                int size = 12;
                for (List<Sheet.Cell> row : sheet.rows) size = Math.max(size,row.get(c).text.length()+3);
                xml.append("<col min='").append(c+1).append("' max='").append(c+1)
                   .append("' width='").append(Math.min(120,size)).append("' customWidth='1'/>");
            }
            xml.append("</cols><sheetData>");
            int r = 0;
            for (List<Sheet.Cell> row : sheet.rows) {
                xml.append("<row r='").append(++r).append("'>");
                for (int c=0; c<row.size(); c++) {
                    Sheet.Cell cell = row.get(c);
                    String t = cell.text.trim();
                    boolean number = t.matches("-?(0|[1-9][0-9]*)(\\.[0-9]+)?")
                            && t.replace("-","").replace(".","").length() <= 15;
                    int style = cell.review ? 2 : (r==1 && !notes ? 1 : 0);
                    if (number && t.matches(".*\\.[0-9]{2}")) style += 3;
                    xml.append("<c r='").append(column(c)).append(r).append("' s='").append(style);
                    if (number) xml.append("'><v>").append(t).append("</v></c>");
                    else xml.append("' t='inlineStr'><is><t xml:space='preserve'>")
                            .append(escaped(t)).append("</t></is></c>");
                }
                xml.append("</row>");
            }
            entry(zip,"xl/worksheets/sheet1.xml",xml.append("</sheetData></worksheet>").toString());
        }
    }
}
