package retro.fdr.bridge;
import android.app.NotificationManager;
import android.content.*;
public final class DecisionReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c,Intent i){
        String hash=i.getStringExtra("hash");int decision=i.getIntExtra("decision",0);
        if(hash==null||!hash.matches("[0-9a-f]{64}")||(decision!=1&&decision!=2))return;
        try(Store s=new Store(c)){s.decide(hash,decision);}
        c.getSystemService(NotificationManager.class).cancel(hash.hashCode());
        BridgeWorker.kick(c);
    }
}
