package kr.ac.daegu.hangeoreum;
import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import java.security.KeyStore;
/** Pairing token storage. Only ciphertext and IV are saved; backups disabled in manifest. */
public final class PairingVault {
 private static final String ALIAS="hangeoreum_lan_token_v4";
 private static SecretKey key() throws Exception {
  KeyStore ks=KeyStore.getInstance("AndroidKeyStore");ks.load(null);
  if(ks.containsAlias(ALIAS))return (SecretKey)ks.getKey(ALIAS,null);
  KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
  gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT).setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setRandomizedEncryptionRequired(true).build());
  return gen.generateKey();
 }
 public static void save(Context c,String value)throws Exception{
  Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.ENCRYPT_MODE,key());
  String ciphertext=Base64.encodeToString(cipher.doFinal(value.getBytes("UTF-8")),Base64.NO_WRAP),iv=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP);
  if(!c.getSharedPreferences("pairing_credentials_v4",0).edit().putString("ciphertext",ciphertext).putString("iv",iv).commit())throw new Exception("Key save failed");
 }
 public static String load(Context c)throws Exception{
  android.content.SharedPreferences p=c.getSharedPreferences("pairing_credentials_v4",0);String s=p.getString("ciphertext",null);if(s==null)return "";
  Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(p.getString("iv",""),Base64.NO_WRAP)));
  return new String(cipher.doFinal(Base64.decode(s,Base64.NO_WRAP)),"UTF-8");
 }
 public static boolean remembered(Context c){return c.getSharedPreferences("pairing_credentials_v4",0).contains("ciphertext");}
 public static void clear(Context c){c.getSharedPreferences("pairing_credentials_v4",0).edit().clear().apply();}
}
