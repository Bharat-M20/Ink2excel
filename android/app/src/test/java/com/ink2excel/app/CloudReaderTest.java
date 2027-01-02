package com.ink2excel.app;

import android.graphics.Bitmap;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.net.URL;
import java.security.cert.Certificate;
import java.util.ArrayList;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONException;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;

import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=35)
public class CloudReaderTest {
    static final String TOKEN="a".repeat(64);
    static final String SERVER="https://test.example";
    static final String TABLE="{\"rows\":[[\"Item\",\"Qty\",\"Price\",\"Total\"],"+
            "[\"Pen\",\"20\",\"1.50\",\"30.00\"],[\"Notebook\",\"5\",\"4.00\",\"20.00\"],"+
            "[\"Eraser\",\"10\",\"0.75\",\"7.50\"]],\"uncertain\":[\"A4\"]}";

    static class Stub extends HttpsURLConnection {
        final ByteArrayOutputStream upload=new ByteArrayOutputStream();
        final String response;
        int status=200;
        Stub(URL url,String response) { super(url); this.response=response; }
        public void disconnect() {}
        public boolean usingProxy() { return false; }
        public void connect() {}
        public String getCipherSuite() { return ""; }
        public Certificate[] getLocalCertificates() { return null; }
        public Certificate[] getServerCertificates() { return null; }
        public int getResponseCode() { return status; }
        public ByteArrayOutputStream getOutputStream() { return upload; }
        public ByteArrayInputStream getInputStream() { return new ByteArrayInputStream(response.getBytes()); }
    }
    static class Server implements CloudReader.Transport {
        final ArrayList<Stub> calls=new ArrayList<>();
        int status=200;
        public Stub open(URL url) {
            boolean info=url.getPath().equals("/v1/providers");
            Stub stub=new Stub(url,info ? "{\"providers\":[\"openai\",\"gemini\"]}" : TABLE);
            if (!info) stub.status=status;
            calls.add(stub);
            return stub;
        }
    }
    @Test public void rejectUnsafeAddressesAndProviderKeys() {
        for (String server:new String[]{"http://test.example","https://x@y.example",
                "https://test.example/key","https://test.example?secret","https://test.example#other","file:///tmp"})
            assertThrows(IllegalArgumentException.class,() -> new CloudReader(server,TOKEN,new Server()));
        assertThrows(IllegalArgumentException.class,() -> new CloudReader(SERVER,"sk-wrong",new Server()));
    }
    @Test public void acceptsOnlyRectangularStringGridsAndKnownReferences() throws Exception {
        for (String bad:new String[]{"{\"rows\":[[\"x\"],[]],\"uncertain\":[]}",
                "{\"rows\":[[1]],\"uncertain\":[]}", "{\"rows\":[[\"x\"]],\"uncertain\":[\"C1\"]}",
                "{\"rows\":[[\"\"]],\"uncertain\":[]}"})
            assertThrows(JSONException.class,() -> CloudReader.parse(new JSONObject(bad),false));
        assertThrows(JSONException.class,() -> CloudReader.parse(new JSONObject(TABLE),true));
    }
    @Test public void comparisonKeepsBothReadingsAndAvoidsMisalignedCrops() throws Exception {
        Sheet cloud=CloudReader.parse(new JSONObject(TABLE),false);
        Sheet local=CloudReader.parse(new JSONObject(TABLE),false);
        local.rows.get(1).get(0).text="Pencil";
        assertTrue(CloudReader.compare(cloud,local,false));
        assertEquals("Pen",cloud.rows.get(1).get(0).text);
        assertEquals("Pencil",cloud.rows.get(1).get(0).offlineText);
        assertTrue(cloud.rows.get(1).get(0).review);
        assertTrue(cloud.rows.get(1).get(3).review);
        assertTrue(cloud.rows.get(3).get(0).review);
        local.rows.get(0).get(0).text="Other";
        local.rows.get(1).get(0).width=123;
        Sheet second=CloudReader.parse(new JSONObject(TABLE),false);
        assertFalse(CloudReader.compare(second,local,false));
        for (var row:second.rows) for (var cell:row) {
            assertTrue(cell.review);
            assertNull(cell.offlineText);
            assertEquals(0,cell.width);
        }
    }
    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void discoverySendsNoImageAndRedirectIsRejected() throws Exception {
        Server mock=new Server();
        CloudReader reader=new CloudReader(SERVER,TOKEN,mock);
        assertArrayEquals(new String[]{"openai","gemini"},reader.providers());
        assertEquals(0,mock.calls.get(0).upload.size());
        Bitmap image=Bitmap.createBitmap(30,40,Bitmap.Config.ARGB_8888);
        mock.status=307;
        assertThrows(CloudReader.Failure.class,() -> reader.scan("gemini",image,true));
        assertEquals(2,mock.calls.size());
        Stub call=mock.calls.get(1);
        assertEquals("/v1/scan/gemini/notes",call.getURL().getPath());
        assertEquals("Bearer "+TOKEN,call.getRequestProperty("Authorization"));
        assertFalse(call.getInstanceFollowRedirects());
        assertFalse(call.getUseCaches());
        assertEquals("POST",call.getRequestMethod());
        assertEquals(0xff,call.upload.toByteArray()[0]&255);
        reader.cancel();
        assertThrows(InterruptedException.class,() -> reader.scan("openai",image,true));
        assertEquals(2,mock.calls.size());
    }
}
