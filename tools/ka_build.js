const fs=require('fs'),{minify}=require('terser'),csso=require('csso'),crypto=require('crypto');
(async()=>{let h=fs.readFileSync(process.argv[2],'utf8');
h=h.replace(/<style>([\s\S]*?)<\/style>/,(m,c)=>'<style>'+csso.minify(c,{restructure:false}).css+'</style>');
const m=h.match(/<script>([\s\S]*?)<\/script>/);const js=(await minify(m[1],{compress:{passes:2},mangle:true})).code;
fs.writeFileSync(process.argv[3],js);const v=crypto.createHash('sha1').update(js).digest('hex').slice(0,8);
h=h.replace(m[0],'@@JS@@').replace(/>\s+</g,'><').replace(/\n\s*/g,'\n').replace('@@JS@@','<script src="https://kingkeysupplies.github.io/kingkey-data/ka/ka.js?v='+v+'"></script>');
fs.writeFileSync(process.argv[4],h);console.log(h.length,js.length,v);})();
