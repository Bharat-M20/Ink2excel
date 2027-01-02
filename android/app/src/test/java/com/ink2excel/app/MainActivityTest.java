package com.ink2excel.app;

import android.content.Intent;
import android.app.Activity;
import android.net.Uri;
import android.os.Looper;
import java.io.File;
import java.util.zip.ZipFile;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.shadows.ShadowAlertDialog;
import android.provider.MediaStore;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.robolectric.Robolectric;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;
import static org.robolectric.Shadows.shadowOf;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=35)
public class MainActivityTest {
    private View find(View root, String label) {
        if (root instanceof TextView && label.contentEquals(((TextView)root).getText())) return root;
        if (root instanceof ViewGroup group) {
            for (int i=0;i<group.getChildCount();i++) {
                View v=find(group.getChildAt(i),label);
                if (v!=null) return v;
            }
        }
        return null;
    }

    @Test public void homeLaunchesCameraAndPickerWithoutServer() throws Exception {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity activity=controller.get();
            View home=activity.findViewById(android.R.id.content);
            assertNotNull(find(home,"Offline"));
            find(home,"Choose a photo").performClick();
            Intent pick=shadowOf(activity).getNextStartedActivity();
            assertEquals(Intent.ACTION_OPEN_DOCUMENT,pick.getAction());
            assertEquals("image/*",pick.getType());
            find(home,"Take a photo").performClick();
            Intent camera=shadowOf(activity).getNextStartedActivity();
            assertEquals(MediaStore.ACTION_IMAGE_CAPTURE,camera.getAction());
            assertEquals("content",camera.getClipData().getItemAt(0).getUri().getScheme());
            assertTrue(camera.hasExtra(MediaStore.EXTRA_OUTPUT));
        }
    }

    private View waitFor(View root,String text) throws Exception {
        for (int attempt=0;attempt<1800;attempt++) {
            shadowOf(Looper.getMainLooper()).idle();
            View view=find(root,text);
            if (view!=null) return view;
            Thread.sleep(50);
        }
        throw new AssertionError("View never appeared: "+text);
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void galleryToEditedWorkbook() throws Exception {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity activity=controller.get();
            View root=activity.findViewById(android.R.id.content);
            find(root,"Choose a photo").performClick();
            int request=shadowOf(activity).getNextStartedActivityForResult().requestCode;
            File image=new File("../../benchmark/dataset/case1_clear_ruled/image.png").getCanonicalFile();
            assertTrue(image.isFile());
            activity.onActivityResult(request,Activity.RESULT_OK,new Intent().setData(Uri.fromFile(image)));
            waitFor(root,"Read handwriting").performClick();
            waitFor(root,"Pencil").performClick();
            var editor=ShadowAlertDialog.getLatestAlertDialog();
            ((android.widget.EditText)find(editor.getWindow().getDecorView(),"Pencil")).setText("007");
            editor.getButton(-1).performClick();
            waitFor(root,"007");
            find(root,"Save Excel file").performClick();
            var save=shadowOf(activity).getNextStartedActivityForResult();
            assertEquals(Intent.ACTION_CREATE_DOCUMENT,save.intent.getAction());
            assertEquals(Workbook.MIME,save.intent.getType());
            File file=new File(activity.getCacheDir(),"edited.xlsx");
            activity.onActivityResult(save.requestCode,Activity.RESULT_OK,new Intent().setData(Uri.fromFile(file)));
            waitFor(root,"Review sheet");
            try (ZipFile zip=new ZipFile(file)) {
                String xml=new String(zip.getInputStream(zip.getEntry("xl/worksheets/sheet1.xml")).readAllBytes());
                assertTrue(xml.contains(">007</t>"));
                assertFalse(xml.contains(">Pencil</t>"));
            }
        }
    }
    private static void dragTo(CropView view,int action,float x,float y) {
        android.view.MotionEvent event=android.view.MotionEvent.obtain(0,0,action,x,y,0);
        try { assertTrue(view.onTouchEvent(event)); } finally { event.recycle(); }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void cropUsesBitmapCoordinatesAndResetsWithoutChangingSource() {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            android.graphics.Bitmap source=android.graphics.Bitmap.createBitmap(
                    800,400,android.graphics.Bitmap.Config.ARGB_8888);
            CropView area=new CropView(controller.get(),source);
            // The photo is letterboxed vertically in a square view.
            area.layout(0,0,600,600);
            float margin=14*area.getResources().getDisplayMetrics().density;
            float top=150+margin/2;
            dragTo(area,android.view.MotionEvent.ACTION_DOWN,margin,top);
            dragTo(area,android.view.MotionEvent.ACTION_MOVE,150+margin/2,300);
            dragTo(area,android.view.MotionEvent.ACTION_UP,150+margin/2,300);
            assertEquals(600,area.result().getWidth(),1);
            assertEquals(200,area.result().getHeight(),1);
            dragTo(area,android.view.MotionEvent.ACTION_DOWN,345,360);
            dragTo(area,android.view.MotionEvent.ACTION_UP,-100,-100);
            assertEquals(0,area.bounds().left);
            assertEquals(0,area.bounds().top);
            area.reset();
            assertEquals(800,area.result().getWidth());
            assertEquals(400,source.getHeight());
        }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void guidedReviewCopyShareAndSaveUseEditedValues() throws Exception {
        android.os.Bundle state=new android.os.Bundle();
        state.putInt("columns",3);
        state.putStringArrayList("cells",new java.util.ArrayList<>(java.util.Arrays.asList(
                "Item","Rate","Amount","Ferns","","18")));
        state.putBooleanArray("review",new boolean[]{false,false,false,true,false,true});
        try (var controller=Robolectric.buildActivity(MainActivity.class).create(state).start().resume().visible()) {
            MainActivity activity=controller.get();
            View root=activity.findViewById(android.R.id.content);
            find(root,"Check 2 cells").performClick();
            var editor=ShadowAlertDialog.getLatestAlertDialog();
            ((android.widget.EditText)find(editor.getWindow().getDecorView(),"Ferns")).setText("Plants");
            editor.getButton(-3).performClick();
            shadowOf(Looper.getMainLooper()).idle();
            editor=ShadowAlertDialog.getLatestAlertDialog();
            assertNotNull(find(editor.getWindow().getDecorView(),"Edit C2"));
            editor.getButton(-1).performClick();
            shadowOf(Looper.getMainLooper()).idle();
            String expected="Item\tRate\tAmount\nPlants\t\t18";
            for (String action:new String[]{"Copy text","Share text","Save .txt"}) {
                find(root,"Text").performClick();
                View panel=ShadowAlertDialog.getLatestAlertDialog().getWindow().getDecorView();
                assertNotNull(find(panel,expected));
                find(panel,action).performClick();
                shadowOf(Looper.getMainLooper()).idle();
                if (action.equals("Copy text")) {
                    var clipboard=activity.getSystemService(android.content.ClipboardManager.class);
                    assertEquals(expected,clipboard.getPrimaryClip().getItemAt(0).getText().toString());
                } else if (action.equals("Share text")) {
                    Intent chooser=shadowOf(activity).getNextStartedActivityForResult().intent;
                    assertEquals(Intent.ACTION_CHOOSER,chooser.getAction());
                    Intent send=chooser.getParcelableExtra(Intent.EXTRA_INTENT);
                    assertEquals("text/plain",send.getType());
                    assertEquals(expected,send.getStringExtra(Intent.EXTRA_TEXT));
                } else {
                    var save=shadowOf(activity).getNextStartedActivityForResult();
                    assertEquals("text/plain",save.intent.getType());
                    File file=new File(activity.getCacheDir(),"output.txt");
                    activity.onActivityResult(save.requestCode,Activity.RESULT_OK,
                            new Intent().setData(Uri.fromFile(file)));
                    waitFor(root,"Review sheet");
                    assertEquals(expected,new String(java.nio.file.Files.readAllBytes(file.toPath()),java.nio.charset.StandardCharsets.UTF_8));
                }
            }
        }
    }
    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void printWrapsLongNotesAndHonorsSelectedPages() throws Exception {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            var activity=controller.get();
            var attributes=new android.print.PrintAttributes.Builder()
                    .setMediaSize(android.print.PrintAttributes.MediaSize.ISO_A4)
                    .setResolution(new android.print.PrintAttributes.Resolution("pdf","PDF",300,300))
                    .setMinMargins(android.print.PrintAttributes.Margins.NO_MARGINS)
                    .setColorMode(android.print.PrintAttributes.COLOR_MODE_COLOR).build();
            StringBuilder text=new StringBuilder();
            for (int i=0;i<150;i++) text.append("Line ").append(i).append('\n');
            var printer=new TextPrintAdapter(activity,text.toString());
            var document=new android.print.pdf.PrintedPdfDocument(activity,attributes);
            try {
                assertTrue(printer.paginate(document)>=2);
                var pages=new android.print.PageRange[]{new android.print.PageRange(1,1)};
                var written=printer.pagesToPrint(pages);
                assertEquals(1,written.size());
                assertEquals(1,written.get(0).getStart());
                // Robolectric does not supply the platform PDF writer. Exercise
                // the same layout and drawing on a native bitmap canvas.
                var bitmap=android.graphics.Bitmap.createBitmap(document.getPageWidth(),
                        document.getPageHeight(),android.graphics.Bitmap.Config.ARGB_8888);
                var canvas=new android.graphics.Canvas(bitmap);
                printer.drawPage(canvas,written.get(0).getStart());
                int[] pixels=new int[bitmap.getWidth()*bitmap.getHeight()];
                bitmap.getPixels(pixels,0,bitmap.getWidth(),0,0,bitmap.getWidth(),bitmap.getHeight());
                assertTrue(java.util.Arrays.stream(pixels).anyMatch(pixel -> pixel!=0));
            } finally {
                document.close();
                printer.onFinish();
            }
        }
    }

    private CloudReaderTest.Server connectWithPhoto(MainActivity activity,View root) throws Exception {
        CloudReaderTest.Server server=new CloudReaderTest.Server();
        activity.cloudTransport=server;
        find(root,"Choose a photo").performClick();
        int request=shadowOf(activity).getNextStartedActivityForResult().requestCode;
        File image=new File("../../benchmark/dataset/case1_clear_ruled/image.png").getCanonicalFile();
        activity.onActivityResult(request,Activity.RESULT_OK,new Intent().setData(Uri.fromFile(image)));
        waitFor(root,"Cloud assist").performClick();
        assertTrue(server.calls.isEmpty());
        var setup=ShadowAlertDialog.getLatestAlertDialog();
        var fields=(ViewGroup)((ViewGroup)shadowOf(setup).getView()).getChildAt(0);
        ((android.widget.EditText)fields.getChildAt(1)).setText(CloudReaderTest.SERVER);
        ((android.widget.EditText)fields.getChildAt(2)).setText(CloudReaderTest.TOKEN);
        setup.getButton(-1).performClick();
        waitFor(root,"Cloud assist");
        assertEquals(1,server.calls.size());
        assertEquals(0,server.calls.get(0).upload.size());
        return server;
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void onlySendAfterConsentAndCompareBeforeExport() throws Exception {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity activity=controller.get();
            View root=activity.findViewById(android.R.id.content);
            var server=connectWithPhoto(activity,root);
            shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(0);
            var consent=ShadowAlertDialog.getLatestAlertDialog();
            assertTrue(shadowOf(consent).getMessage().toString().contains(CloudReaderTest.SERVER));
            consent.getButton(-2).performClick();
            shadowOf(Looper.getMainLooper()).idle();
            assertEquals(1,server.calls.size());
            find(root,"Cloud assist").performClick();
            shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(1);
            ShadowAlertDialog.getLatestAlertDialog().getButton(-1).performClick();
            waitFor(root,"Review sheet");
            assertEquals(2,server.calls.size());
            assertEquals("/v1/scan/gemini/table",server.calls.get(1).getURL().getPath());
            assertTrue(server.calls.get(1).upload.size()>100);
            find(root,"Pen").performClick();
            var editor=ShadowAlertDialog.getLatestAlertDialog();
            find(editor.getWindow().getDecorView(),"Use offline reading · Pencil").performClick();
            editor.getButton(-1).performClick();
            waitFor(root,"Pencil");
            find(root,"Save Excel file").performClick();
            var save=shadowOf(activity).getNextStartedActivityForResult();
            File file=new File(activity.getCacheDir(),"combined.xlsx");
            activity.onActivityResult(save.requestCode,Activity.RESULT_OK,new Intent().setData(Uri.fromFile(file)));
            waitFor(root,"Review sheet");
            try (ZipFile zip=new ZipFile(file)) {
                String xml=new String(zip.getInputStream(zip.getEntry("xl/worksheets/sheet1.xml")).readAllBytes());
                assertTrue(xml.contains(">Pencil</t>"));
                assertFalse(xml.contains(">Pen</t>"));
            }
            assertEquals(2,server.calls.size());
        }
    }

    @Test @GraphicsMode(GraphicsMode.Mode.NATIVE)
    public void rateLimitShowsOfflineSheetWithoutRetry() throws Exception {
        try (var controller=Robolectric.buildActivity(MainActivity.class).setup()) {
            MainActivity activity=controller.get();
            View root=activity.findViewById(android.R.id.content);
            var server=connectWithPhoto(activity,root);
            server.status=429;
            shadowOf(ShadowAlertDialog.getLatestAlertDialog()).clickOnItem(0);
            ShadowAlertDialog.getLatestAlertDialog().getButton(-1).performClick();
            waitFor(root,"Review sheet");
            assertNotNull(find(root,"Cloud limit reached. Showing the offline scan."));
            assertNotNull(find(root,"Pencil"));
            assertEquals(2,server.calls.size());
        }
    }
}
