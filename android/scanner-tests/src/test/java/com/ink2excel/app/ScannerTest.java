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
                Files.readString(ASSETS.resolve("alphabet.txt")));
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

    @Test public void rejectsEmptyPhotos() throws Exception {
        try (LineReader reader=reader()) {
            PageScanner blank = new PageScanner(300,200,new int[60000]);
            assertThrows(IllegalArgumentException.class,() -> blank.scan(reader,false,(n,total) -> {}));
        }
    }
}
