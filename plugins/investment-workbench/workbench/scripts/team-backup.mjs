import {Store} from '../src/core.mjs';
import {createTeamBackup,restoreTeamBackup} from '../src/team-backup.mjs';
const [command,a,b,c,knowledgeDirectory,projectRoot]=process.argv.slice(2);
if(command==='create'&&a&&b&&c){const db=new Store(a);try{const result=await createTeamBackup({db,dataDirectory:b,destination:c,knowledgeDirectory,projectRoot});console.log(JSON.stringify({files:result.files.length,created:result.created,destination:c,database:result.database}));}finally{db.close();}}
else if(command==='restore'&&a&&b)console.log(JSON.stringify(await restoreTeamBackup({backupDirectory:a,destination:b})));
else throw Error('用法：create <SQLite文件> <数据根目录> <空备份目录> [授权的知识库根目录] [原工程根目录]；restore <备份目录> <空恢复目录>');
