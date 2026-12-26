package retro.fdr.bridge;

import android.app.*;
import android.content.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.*;
import android.provider.DocumentsContract;
import android.view.*;
import android.widget.*;
import com.google.android.gms.auth.api.identity.*;
import java.util.*;

public final class MainActivity extends Activity {
    static final int BG=0xff141414,FG=0xffece8df,MUTED=0xffa7a29b,PANEL=0xff222222;
    static final int PICK=11,AUTH=12,NOTIFY=13,IMPORT=14;
    final Handler handler=new Handler(Looper.getMainLooper());
    LinearLayout root,items;TextView state;String filter="Inbox";
    String focused="";
    DuplicateReview.Result reviewResult; boolean reviewBusy=false; String reviewError="";
    final Runnable tick=new Runnable(){public void run(){if(!isFinishing()){if(!filter.equals("Duplicates"))renderList();handler.postDelayed(this,5000);}}};
    @Override public void onCreate(Bundle b){
        super.onCreate(b);getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);
        focused=getIntent().getStringExtra("hash");if(focused==null)focused="";
        if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},NOTIFY);
        build();BridgeWorker.schedule(this);BridgeWorker.kick(this);
    }
    @Override protected void onResume(){super.onResume();BridgeWorker.kick(this);handler.removeCallbacks(tick);handler.post(tick);}
    @Override protected void onPause(){handler.removeCallbacks(tick);super.onPause();}
    int dp(float x){return Math.round(x*getResources().getDisplayMetrics().density);}
    TextView text(String s,int size,int color){TextView t=new TextView(this);t.setText(s);t.setTextSize(size);t.setTextColor(color);t.setPadding(0,dp(4),0,dp(4));return t;}
    LinearLayout col(){LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);return v;}
    Button btn(String s,Runnable r){Button b=new Button(this);b.setText(s);b.setAllCaps(false);b.setTextColor(FG);b.setOnClickListener(v->r.run());return b;}
    void build(){
        root=col();root.setBackgroundColor(BG);root.setPadding(dp(18),dp(20),dp(18),dp(12));
        if(Build.VERSION.SDK_INT>=35)root.setOnApplyWindowInsetsListener((v,in)->{android.graphics.Insets x=in.getInsets(WindowInsets.Type.systemBars());v.setPadding(dp(18)+x.left,dp(14)+x.top,dp(18)+x.right,dp(8)+x.bottom);return in;});
        TextView logo=text("fever",38,FG);logo.setTypeface(Typeface.create("serif",Typeface.NORMAL));root.addView(logo);root.addView(text("FDR BRIDGE    /    PHOTO ARCHIVE",12,MUTED));
        LinearLayout controls=new LinearLayout(this);controls.addView(btn("Pasta Snapseed",this::pick),new LinearLayout.LayoutParams(0,-2,1));controls.addView(btn("Google Drive",this::account),new LinearLayout.LayoutParams(0,-2,1));root.addView(controls);
        state=text("",13,MUTED);root.addView(state);
        LinearLayout bar=new LinearLayout(this);for(String n:new String[]{"Inbox","Archive","Queue","Posted"}){bar.addView(btn(n,()->{filter=n;focused="";renderList();}),new LinearLayout.LayoutParams(0,-2,1));}root.addView(bar);
        root.addView(btn("Duplicates",()->{filter="Duplicates";focused="";refreshReviews();}));
        LinearLayout actions=new LinearLayout(this);actions.addView(btn("Sincronizar",()->{BridgeWorker.kick(this);toast("Verificação solicitada.");}),new LinearLayout.LayoutParams(0,-2,1));actions.addView(btn("Incluir anteriores",this::old),new LinearLayout.LayoutParams(0,-2,1));root.addView(actions);
        root.addView(btn("Importar fotos selecionadas",this::pickPhotos));
        ScrollView scroll=new ScrollView(this);items=col();scroll.addView(items);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);renderList();
    }
    String label(Store.Photo p){if(p.decision==5)return "Limpa da fila local · sem alterações no Drive ou no site";if(p.decision==4)return "Retirada solicitada · aguardando confirmação";if(p.decision==3)return p.stage.equals("DELETE_BLOCKED")?"Exclusão bloqueada: cópia anterior, duplicada ou vinculada à publicação.":"Exclusão pendente · aguardando verificação do Drive e do site";if(p.stage.equals("PUBLISHED"))return "Publicado no site";if(p.decision==1)return p.stage.equals("QUEUED")?"Na fila do GitHub":"Aprovado · aguardando envio";return p.stage.equals("BACKED_UP")?"Backup confirmado no Drive":"Original preservado localmente";}
    void renderList(){
        if(items==null)return;
        android.content.SharedPreferences pref=Store.prefs(this);
        state.setText((pref.getString("tree","").isEmpty()?"Selecione a pasta de exportação do Snapseed.":"Pasta conectada.")+"\n"+pref.getString("status","Aguardando primeira verificação."));
        if(filter.equals("Duplicates")){renderReviews();return;}
        items.removeAllViews();int n=0;
        if(filter.equals("Posted")){
            items.addView(btn("Gerenciar fotos publicadas",this::openPublishedAdmin));
        }
        if(filter.equals("Queue")){
            items.addView(btn("Limpar publicadas do app",this::confirmCleanPublished));
            items.addView(text("Limpar só no app encerra o acompanhamento local. A fila do Drive e o site permanecem intactos.",12,MUTED));
        }
        try(Store s=new Store(this)){
            for(Store.Photo p:s.all()){
                if(p.stage.equals("DELETED"))continue;
                boolean show=filter.equals("Inbox")?(p.decision==0||p.decision==3):filter.equals("Archive")?p.decision!=1&&p.decision!=4:filter.equals("Queue")?(p.decision==4||p.decision==1&&!p.stage.equals("PUBLISHED")):p.stage.equals("PUBLISHED");
                if(!show&&!p.hash.equals(focused))continue;
                if(++n>50)break;
                LinearLayout card=col();card.setPadding(dp(10),dp(10),dp(10),dp(10));card.setBackgroundColor(PANEL);
                android.graphics.Bitmap bm=Store.thumb(p.file(this),360);
                if(bm!=null){ImageView image=new ImageView(this);image.setImageBitmap(bm);image.setScaleType(ImageView.ScaleType.FIT_CENTER);card.addView(image,new LinearLayout.LayoutParams(-1,dp(190)));}
                card.addView(text(p.name,15,FG));card.addView(text(label(p),12,MUTED));
                if(p.decision==0||p.decision==2){
                    card.addView(btn("Sim, publicar no site",()->decide(p,1)));
                    if(p.decision==0)card.addView(btn("Só arquivar",()->decide(p,2)));
                    Button remove=btn("Excluir fotografia",()->confirmDelete(p));remove.setTextColor(0xffff9999);card.addView(remove);
                }else if(p.decision==1&&!p.stage.equals("PUBLISHED")){
                    Button cancel=btn("Retirar da fila",()->confirmCancel(p));cancel.setTextColor(0xffff9999);card.addView(cancel);
                }else if(p.decision==3&&p.stage.equals("DELETE_BLOCKED")){
                    card.addView(btn("Manter no acervo",()->{
                        try(Store db=new Store(this)){db.restoreBlocked(p.hash);}
                        BridgeWorker.kick(this);renderList();
                    }));
                }
                if(p.decision==4||(p.decision==1&&!p.stage.equals("PUBLISHED")))
                    card.addView(btn("Limpar só no app",()->confirmDismissLocal(p)));
                LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(12);items.addView(card,lp);
            }
        }
        if(n==0)items.addView(text("Nenhuma fotografia nesta seção.",15,MUTED));
    }
    void openPublishedAdmin(){
        String url="https://feverdreamsretro.github.io/admin.html";
        Intent intent=new Intent(Intent.ACTION_VIEW,Uri.parse(url));
        intent.addCategory(Intent.CATEGORY_BROWSABLE);
        try{startActivity(intent);}
        catch(ActivityNotFoundException e){
            new AlertDialog.Builder(this).setTitle("Gerenciar fotos publicadas")
                .setMessage("Nenhum navegador disponível. Abra este endereço em outro dispositivo:\n"+url)
                .setPositiveButton("Fechar",null).show();
        }
    }
    void refreshReviews(){
        if(reviewBusy){renderList();return;}
        reviewBusy=true;reviewError="";reviewResult=null;renderList();
        new Thread(()->{
            DuplicateReview.Result r=null;String error="";
            try{r=DuplicateReview.scan(getApplicationContext());}catch(Exception e){error=e.getMessage()==null?"Falha na consulta. Tente novamente.":e.getMessage();}
            DuplicateReview.Result result=r;String message=error;
            runOnUiThread(()->{if(isFinishing()||isDestroyed())return;reviewBusy=false;reviewResult=result;reviewError=message;if(filter.equals("Duplicates"))renderList();});
        },"fdr-review-scan").start();
    }
    void reviewImage(LinearLayout row,android.graphics.Bitmap bm,String caption,Runnable open){
        LinearLayout cell=col();cell.setPadding(dp(4),0,dp(4),0);
        ImageView image=new ImageView(this);image.setImageBitmap(bm);image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        image.setContentDescription(caption);image.setOnClickListener(v->open.run());cell.addView(image,new LinearLayout.LayoutParams(-1,dp(150)));
        cell.addView(text(caption,12,FG));row.addView(cell,new LinearLayout.LayoutParams(0,-2,1));
    }
    void zoomReview(android.graphics.Bitmap bm,String title){
        ImageView image=new ImageView(this);image.setImageBitmap(bm);image.setAdjustViewBounds(true);image.setScaleType(ImageView.ScaleType.FIT_CENTER);
        new AlertDialog.Builder(this).setTitle(title).setView(image).setPositiveButton("Fechar",null).show();
    }
    void renderReviews(){
        items.removeAllViews();items.addView(text("Possíveis duplicatas",21,FG));
        items.addView(btn("Atualizar revisão",this::refreshReviews));
        if(reviewBusy){items.addView(text("Consultando o relatório e as miniaturas…",14,MUTED));return;}
        if(!reviewError.isEmpty()){items.addView(text(reviewError,14,MUTED));return;}
        if(reviewResult==null){items.addView(text("Atualize para conferir a fila e a auditoria diária.",14,MUTED));return;}
        items.addView(text(reviewResult.message,13,MUTED));
        if(reviewResult.items.isEmpty()){items.addView(text("Nenhuma suspeita disponível para revisão no último relatório.",15,FG));return;}
        items.addView(text(reviewResult.items.size()+" pendência(s)",14,MUTED));
        for(DuplicateReview.Item item:reviewResult.items){
            LinearLayout card=col();card.setPadding(dp(10),dp(8),dp(10),dp(8));card.setBackgroundColor(PANEL);
            card.addView(text(item.published()?"Auditoria de fotos publicadas":"Foto aguardando publicação",14,FG));
            for(DuplicateReview.Ref ref:item.refs){
                LinearLayout pair=new LinearLayout(this);
                reviewImage(pair,item.image,item.name,()->zoomReview(item.image,item.name));
                String name=String.format(Locale.ROOT,"FDR %04d · publicada",ref.code);
                reviewImage(pair,ref.image,name,()->startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(Cloud.WEB+"photographs/full/"+ref.id+".jpg"))));
                card.addView(pair);
            }
            if(item.published()){
                card.addView(btn("Abrir aviso no GitHub",()->startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(item.issueUrl)))));
                card.addView(btn("Marcar como revisado neste aparelho",()->{
                    Store.prefs(this).edit().putBoolean(item.reviewKey,true).apply();reviewResult.items.remove(item);renderList();
                }));
            }else{
                card.addView(btn("Confirm duplicate",()->reviewDecision(item,false)));
                card.addView(btn("Keep both photographs",()->reviewDecision(item,true)));
                card.addView(text("Você pode revisar depois. A foto continuará protegida na fila.",12,MUTED));
            }
            LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(12);items.addView(card,lp);
        }
    }
    void reviewDecision(DuplicateReview.Item item,boolean keep){
        if(reviewBusy)return;
        new AlertDialog.Builder(this).setTitle(keep?"Publicar mesmo assim?":"Confirmar duplicata?")
            .setMessage(keep?"Autoriza a publicação desta versão exata caso todas as referências sejam as mesmas.":"Move somente esta cópia da fila para o Master Archive. Nenhuma imagem será excluída.")
            .setNegativeButton("Cancelar",null).setPositiveButton(keep?"Autorizar":"Arquivar",(d,w)->{
                reviewBusy=true;renderList();
                new Thread(()->{
                    String msg;boolean ok=false;
                    try{DuplicateReview.decide(getApplicationContext(),item,keep);ok=true;msg=keep?"Autorizada para o próximo ciclo do GitHub.":"Cópia removida da fila e preservada no Master Archive.";}
                    catch(Exception e){msg=e.getMessage()==null?"Não foi possível concluir. Atualize e tente novamente.":e.getMessage();}
                    String result=msg;boolean success=ok;
                    runOnUiThread(()->{if(isFinishing()||isDestroyed())return;reviewBusy=false;toast(result);if(success)BridgeWorker.kick(this);if(filter.equals("Duplicates"))refreshReviews();});
                },"fdr-review-decision").start();
            }).show();
    }
    void decide(Store.Photo p,int d){
        try(Store s=new Store(this)){if(!s.decide(p.hash,d)){toast("Esta fotografia já mudou de estado.");renderList();return;}}
        getSystemService(NotificationManager.class).cancel(p.hash.hashCode());focused="";BridgeWorker.kick(this);renderList();
        toast(d==1?"Aprovada para publicação no site.":"Mantida no acervo.");
    }
    void confirmDismissLocal(Store.Photo p){
        new AlertDialog.Builder(this).setTitle("Limpar só no app?")
            .setMessage(p.name+"\n\nEncerra o acompanhamento desta foto e impede novos envios pelo app. O registro fica no Archive. Não altera o Google Drive, o GitHub, o site nem o arquivo original. Se ainda houver uma cópia real na fila do Drive, ela continuará lá.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Limpar registro",(d,w)->{
                toast("Aguardando a limpeza local…");
                new Thread(()->{
                    boolean changed;
                    synchronized(Store.SCAN_LOCK){try(Store s=new Store(this)){changed=s.dismissQueueLocal(p.hash);}}
                    runOnUiThread(()->{if(isFinishing()||isDestroyed())return;focused="";renderList();toast(changed?"Registro limpo apenas no app.":"Esta foto já saiu da fila.");});
                },"fdr-local-dismiss").start();
            }).show();
    }
    void confirmCleanPublished(){
        new AlertDialog.Builder(this).setTitle("Limpar fotos já publicadas?")
            .setMessage("Confere o site pelo identificador exato e limpa apenas os registros locais das fotos que já foram publicadas. Nenhum arquivo será removido do Drive ou do site.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Conferir e limpar",(d,w)->{
                toast("Conferindo as fotos já publicadas…");
                new Thread(()->{
                    String message;
                    try{
                        int count;
                        synchronized(Store.SCAN_LOCK){
                            Set<String> published=Cloud.deployed();
                            try(Store s=new Store(this)){count=s.dismissPublishedQueueLocal(published);}
                        }
                        message=count+" registro(s) limpo(s) apenas no app.";
                    }catch(Exception e){message="Não foi possível verificar o site. Nenhum registro foi limpo.";}
                    String result=message;
                    runOnUiThread(()->{if(isFinishing()||isDestroyed())return;focused="";renderList();toast(result);});
                },"fdr-local-clean").start();
            }).show();
    }
    void confirmCancel(Store.Photo p){
        new AlertDialog.Builder(this).setTitle("Desfazer aprovação?")
            .setMessage(p.name+"\n\nA cópia de publicação será retirada da fila. O original no celular e no Master Archive será preservado. Se já estiver publicado, o site não será alterado.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Retirar da fila",(d,w)->{
                try(Store s=new Store(this)){if(!s.requestCancel(p.hash)){toast("A fotografia já mudou de estado.");renderList();return;}}
                getSystemService(NotificationManager.class).cancel(p.hash.hashCode());focused="";
                BridgeWorker.kickCancel(this);renderList();toast("Retirada solicitada. Aguarde a confirmação.");
            }).show();
    }
    void confirmDelete(Store.Photo p){
        new AlertDialog.Builder(this).setTitle("Excluir fotografia?")
            .setMessage(p.name+"\n\nA cópia criada pelo Bridge no Master Archive será enviada à lixeira do Drive e a cópia interna será removida. A foto original do celular permanece intacta. Fotos vinculadas à publicação ou cópias anteriores serão protegidas.")
            .setNegativeButton("Cancelar",null).setPositiveButton("Excluir",(d,w)->{
                try(Store s=new Store(this)){if(!s.requestDelete(p.hash)){toast("Esta fotografia não pode ser excluída neste estado.");return;}}
                getSystemService(NotificationManager.class).cancel(p.hash.hashCode());focused="";
                BridgeWorker.kick(this);renderList();toast("Exclusão solicitada. Aguarde a confirmação da sincronização.");
            }).show();
    }
    void pickPhotos(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("image/*");i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(i,IMPORT);
    }
    void importPhotos(Intent data){
        ArrayList<Uri> uris=new ArrayList<>();
        if(data.getClipData()!=null){for(int i=0;i<data.getClipData().getItemCount();i++)uris.add(data.getClipData().getItemAt(i).getUri());}
        else if(data.getData()!=null)uris.add(data.getData());
        if(uris.isEmpty())return;
        toast("Importando fotos selecionadas.");
        new Thread(()->{
            int added=0,failed=0,skipped=0;
            synchronized(Store.SCAN_LOCK){
                try(Store s=new Store(this)){for(Uri uri:uris){try{if(s.importSelected(uri))added++;else skipped++;}catch(Exception e){failed++;}}}
            }
            String msg=added+" importadas · "+skipped+" já conhecidas · "+failed+" falhas.";
            runOnUiThread(()->{filter="Inbox";focused="";renderList();toast(msg);BridgeWorker.kick(this);});
        },"fdr-import").start();
    }
    void pick(){
        Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION|Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        startActivityForResult(i,PICK);
    }
    void old(){
        if(Store.prefs(this).getString("tree","").isEmpty()){toast("Escolha a pasta primeiro.");return;}
        new AlertDialog.Builder(this).setTitle("Incluir fotos anteriores?").setMessage("Todas as imagens elegíveis da pasta serão copiadas para o acervo local e, quando conectado, para o Master Archive. Nenhuma será publicada sem aprovação.").setNegativeButton("Cancelar",null).setPositiveButton("Incluir",(d,w)->{Store.prefs(this).edit().putLong("since",0).apply();BridgeWorker.kick(this);}).show();
    }
    void account(){
        EditText email=new EditText(this);email.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);email.setSingleLine(true);email.setHint("E-mail da conta FDR");email.setText(Store.prefs(this).getString("email",""));email.setTextColor(FG);email.setHintTextColor(MUTED);
        new AlertDialog.Builder(this).setTitle("Conectar Google Drive").setMessage("Use a conta que contém as três pastas FDR. O Google exige autorização de Drive para acessar pastas existentes. O Bridge usa somente as pastas FDR, sem salvar a senha ou token.").setView(email)
        .setNegativeButton("Cancelar",null).setPositiveButton("Autorizar",(d,w)->{
            String e=email.getText().toString().trim();if(!android.util.Patterns.EMAIL_ADDRESS.matcher(e).matches()){toast("Informe um e-mail válido.");return;}
            Store.prefs(this).edit().putString("email",e).putBoolean("authorized",false).apply();authorize(e);
        }).show();
    }
    void authorize(String email){
        Identity.getAuthorizationClient(this).authorize(Cloud.request(email)).addOnSuccessListener(r->{
            if(r.hasResolution()){
                try{startIntentSenderForResult(r.getPendingIntent().getIntentSender(),AUTH,null,0,0,0);}catch(Exception e){toast("Não foi possível abrir a autorização.");}
            }else if(r.getAccessToken()!=null)authorized();else toast("Autorização não concluída.");
        }).addOnFailureListener(e->{BridgeWorker.status(this,"Google Drive: autorização indisponível. Verifique o cliente OAuth e a assinatura do APK.");renderList();toast("Falha de autorização. Verifique a configuração OAuth.");});
    }
    void authorized(){Store.prefs(this).edit().putBoolean("authorized",true).apply();BridgeWorker.kick(this);toast("Autorização recebida. Validando pastas.");}
    @Override protected void onActivityResult(int req,int res,Intent data){
        super.onActivityResult(req,res,data);if(res!=RESULT_OK||data==null)return;
        if(req==PICK){
            Uri tree=data.getData();if(tree==null)return;
            try{getContentResolver().takePersistableUriPermission(tree,Intent.FLAG_GRANT_READ_URI_PERMISSION);
                Store.prefs(this).edit().putString("tree",tree.toString()).putLong("since",System.currentTimeMillis()).apply();BridgeWorker.kick(this);toast("Pasta selecionada. Novas exportações serão detectadas.");renderList();
            }catch(Exception e){toast("Não foi possível persistir o acesso à pasta.");}
        }else if(req==IMPORT){importPhotos(data);
        }else if(req==AUTH){try{AuthorizationResult r=Identity.getAuthorizationClient(this).getAuthorizationResultFromIntent(data);if(r.getAccessToken()!=null)authorized();}catch(Exception e){toast("Autorização não concluída.");}}
    }
    void toast(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
}



