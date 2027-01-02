package com.ink2excel.app;

import org.junit.Test;
import static org.junit.Assert.*;
import java.nio.file.Files;
import java.nio.file.Path;
import java.io.File;
import java.awt.image.BufferedImage;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;
import javax.xml.parsers.DocumentBuilderFactory;

public class ScannerTest {
    private static final Path ASSETS=Path.of("../../ink2excel/resources/ocr");
    private static final Path DATA=Path.of("../../benchmark/dataset");
    private static final Path OUTPUT=Path.of("build/test-sheets");

    private static LineReader reader() throws Exception {
        return new LineReader(Files.readAllBytes(ASSETS.resolve("english.onnx")),
                Files.readString(ASSETS.resolve("alphabet.txt")),Files.readString(ASSETS.resolve("words.txt")),Files.readAllBytes(ASSETS.resolve("digits.onnx")));
    }

    @Test public void scanRepositoryExamples() throws Exception {
        Files.createDirectories(OUTPUT);
        try (LineReader reader=reader()) {
            File[] cases=DATA.toFile().listFiles(f -> f.getName().startsWith("case"));
            assertEquals(4,cases.length);
            for (File dir : cases) {
                BufferedImage img=ImageIO.read(new File(dir,"image.png"));
                int w=img.getWidth(), h=img.getHeight();
                PageScanner page=new PageScanner(w,h,img.getRGB(0,0,w,h,null,0,w));
                assertEquals(0,page.skew(),.25);
                Sheet sheet=page.scan(reader,false,(n,total) -> {});
                int number=dir.getName().charAt(4)-'1';
                int size=number==2 ? 5 : 4;
                assertEquals(size,sheet.rows.size());
                assertEquals(size,sheet.columns);
                assertEquals(new String[]{"Pencil","Alice","15/03/2026","SKU-902B"}[number],
                        sheet.rows.get(1).get(0).text);
                Workbook.write(Files.newOutputStream(OUTPUT.resolve(dir.getName()+".xlsx")),sheet,false);
            }
        }
    }

    @Test public void workbookEscapesUserInputAndPreservesNumbers() throws Exception {
        Sheet sheet=new Sheet(2,28);
        sheet.rows.get(1).get(0).text="0039";
        sheet.rows.get(1).get(1).text="=1+2";
        sheet.rows.get(1).get(2).text="A & B < 10";
        sheet.rows.get(1).get(3).text="42.30";
        sheet.rows.get(1).get(3).review=true;
        Files.createDirectories(OUTPUT);
        Path path=OUTPUT.resolve("edited.xlsx");
        Workbook.write(Files.newOutputStream(path),sheet,false);
        try (ZipFile zip=new ZipFile(path.toFile())) {
            var xml=DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(
                    zip.getInputStream(zip.getEntry("xl/worksheets/sheet1.xml")));
            assertEquals(0,xml.getElementsByTagName("f").getLength());
            var cells=xml.getElementsByTagName("c");
            assertEquals("0039",cells.item(28).getTextContent());
            assertEquals("=1+2",cells.item(29).getTextContent());
            assertEquals("A & B < 10",cells.item(30).getTextContent());
            assertEquals("42.30",xml.getElementsByTagName("v").item(0).getTextContent());
            assertEquals("AB2",cells.item(55).getAttributes().getNamedItem("r").getNodeValue());
        }
    }

    @Test public void angledFormKeepsAmountColumnAndSkipsFooter() throws Exception {
        var bytes=new java.io.ByteArrayOutputStream();
        assertTrue(ImageIO.write(SlopedForm.render(.12),"jpg",bytes));
        BufferedImage image=ImageIO.read(new java.io.ByteArrayInputStream(bytes.toByteArray()));
        int w=image.getWidth(),h=image.getHeight();
        PageScanner scanner=new PageScanner(w,h,image.getRGB(0,0,w,h,null,0,w));
        assertTrue(scanner.hasForm());
        try (LineReader reader=reader()) {
            Sheet result=scanner.scan(reader,false,(n,total)->assertTrue(n<=total));
            assertEquals(4,result.columns);
            assertEquals(12,result.rows.size());
            assertEquals("Amount",result.rows.get(0).get(3).text);
            assertEquals("Cleaning",result.rows.get(1).get(1).text);
            for (int i=1;i<=10;i++) {
                var row=result.rows.get(i);
                assertEquals("",row.get(2).text);
                assertEquals(String.valueOf(i+100),row.get(3).text);
                for (Sheet.Cell cell:row) {
                    assertTrue(cell.x>=0 && cell.y>=0);
                    assertTrue(cell.x+cell.width<=w && cell.y+cell.height<=h);
                }
            }
            assertEquals("Total",result.rows.get(11).get(2).text);
            assertEquals("1055",result.rows.get(11).get(3).text);
            assertTrue(result.checkTotal().startsWith("Amounts add up"));
            Files.createDirectories(OUTPUT);
            Workbook.write(Files.newOutputStream(OUTPUT.resolve("tilted.xlsx")),result,false);
        }
    }

    @Test public void comparingTotalsNeverRewritesValues() {
        Sheet sheet=new Sheet(4,2);
        sheet.rows.get(0).get(1).text="Amount";
        sheet.rows.get(1).get(1).text="111.10";
        sheet.rows.get(2).get(1).text="0.20";
        sheet.rows.get(3).get(0).text="Total";
        sheet.rows.get(3).get(1).text="111.35";
        assertTrue(sheet.checkTotal().contains("111.30"));
        assertEquals("111.35",sheet.rows.get(3).get(1).text);
        sheet.rows.get(3).get(1).text="111.3";
        assertTrue(sheet.checkTotal().startsWith("Amounts add up"));
        sheet.rows.get(1).get(1).text="I11.10";
        assertTrue(sheet.checkTotal().contains("B2"));
        sheet.rows.get(3).get(0).text="Other";
        assertEquals("",sheet.checkTotal());
    }

    @Test public void onlyReconsiderAlternativesSeenInAnUncertainDescription() {
        Sheet sheet=new Sheet(4,2);
        sheet.rows.get(1).get(0).text="Green slate";
        Sheet.Cell uncertain=sheet.rows.get(2).get(0);
        uncertain.text="Blue state";
        uncertain.review=true;
        uncertain.score=.78f;
        uncertain.alternatives=java.util.Arrays.asList("Blue state","Blue slate");
        Sheet.Cell other=sheet.rows.get(3).get(0);
        other.text="Blue state";
        other.review=true;
        other.alternatives=java.util.Arrays.asList("Blue state","Blues");
        sheet.compareDescriptions();
        assertEquals("Blue slate",uncertain.text);
        assertTrue(uncertain.review);
        assertEquals("Blue state",other.text);
    }

    @Test public void rejectsEmptyPhotos() throws Exception {
        try (LineReader reader=reader()) {
            PageScanner blank = new PageScanner(300,200,new int[60000]);
            assertThrows(IllegalArgumentException.class,() -> blank.scan(reader,false,(n,total) -> {}));
        }
    }

    @Test public void englishDecoderRequiresVisualEvidenceAndProtectsCodes() {
        String[] alphabet="abcdefghijklmnopqrstuvwxyz".split("");
        WordDecoder decoder=new WordDecoder(alphabet,new String[]{"cat"});
        float[][] scores=new float[3][27];
        scores[0][3]=scores[2][20]=1;
        scores[1][15]=.6f;
        scores[1][1]=.4f;
        int[] positions={0,1,2};
        assertEquals("cat",decoder.decode("cot",scores,positions,3));
        assertEquals("Cot",decoder.decode("Cot",scores,positions,3));
        assertEquals("cot5",decoder.decode("cot5",scores,new int[]{0,1,2,3},4));
        assertEquals("cot",new WordDecoder(alphabet,new String[]{"cat","cot"}).decode("cot",scores,positions,3));
        scores[1][15]=1;
        scores[1][1]=0;
        assertEquals("cot",decoder.decode("cot",scores,positions,3));
    }

    @Test public void blankSeparatesRepeatedLetters() {
        WordDecoder decoder=new WordDecoder("abcdefghijklmnopqrstuvwxyz".split(""),new String[]{"all"});
        float[][] scores=new float[4][27];
        scores[0][1]=scores[1][12]=scores[2][0]=1;
        scores[3][9]=.59f;
        scores[3][12]=.41f;
        assertEquals("all",decoder.decode("ali",scores,new int[]{0,1,3},3));
    }

    @Test public void rupeeTotalsRecognizeGroupingAndKeepOriginalText() {
        assertTrue(Sheet.amountHeading("Amount (₹)"));
        assertFalse(Sheet.amountHeading("Amount (₹"));
        assertFalse(Sheet.amountHeading("Amount paid yesterday"));
        for (String invalid:new String[]{"₹","1,23","2,998,45","4.5.0","₹ 1O","5 500","4/9"})
            assertNull(Sheet.parseAmount(invalid));
        Sheet sheet=new Sheet(4,2);
        sheet.rows.get(0).get(1).text="Amt. INR";
        sheet.rows.get(1).get(1).text="₹ 1,23,456.20";
        sheet.rows.get(2).get(1).text="Rs. -0.10";
        sheet.rows.get(3).get(0).text="Grand Total";
        sheet.rows.get(3).get(1).text="INR 123,456.10";
        assertTrue(sheet.checkTotal().startsWith("Amounts add up"));
        assertEquals("₹ 1,23,456.20",sheet.rows.get(1).get(1).text);
    }

    @Test public void wholeNumberCheckProtectsPunctuationAndFlagsInvalidAmounts() throws Exception {
        try (LineReader reader=reader()) {
            for (String value:new String[]{"-35","18.99","₹10","1,200","4/05"}) {
                Sheet.Cell cell=new Sheet.Cell();
                cell.text=value;
                reader.verifyAmount(cell,new byte[400],20,0,0,20,20);
                assertEquals(value,cell.text);
                assertNull(cell.suggestion);
                assertEquals(value.equals("4/05"),cell.review);
            }
        }
    }
}
