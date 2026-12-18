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
        for (int attempt=0;attempt<900;attempt++) {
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
}
