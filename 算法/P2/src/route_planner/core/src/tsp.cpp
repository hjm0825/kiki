#include <route_planner_core/tsp.hpp>
#include <cstdlib>
#include <ctime>
#include <utility>

namespace gp_core {

TspSearch::TspSearch(double iterations, AlgorithmLog log)
  : E_(0.000000001), L_(iterations), AT_(0.999), T_(1), log_(log) {}

tsp::tsp(AlgorithmLog log)
  : TspSearch(200000, log), djiplanner_(log) {}

tsp::tsp(GeometryGraph map, AlgorithmLog log)
  : TspSearch(20000, log), djiplanner_(std::move(map), log) {}

bool TspSearch::extenedpth()
{
	if(indexpath_.size() < 2)
		return false;
	allpath_.clear();
	pathflag_.clear();
	pathid_.clear();
	allpath_.push_back(indexpath_[0].second);
	pathflag_.push_back(0);
	pathid_.push_back(-1);
	for(int i=1;i<indexpath_.size();i++)
	{
		std::vector<int> djipath = solver().findShortestPath(indexpath_[i-1].second,indexpath_[i].second);
		for(int j=1;j<int(djipath.size()) - 1;j++)
		{
			allpath_.push_back(djipath[j]);
			pathflag_.push_back(-1);
			pathid_.push_back(-1);
		}
		allpath_.push_back(indexpath_[i].second);
		pathflag_.push_back(i);
		pathid_.push_back(indexpath_[i].first);
	}
	return true;
}
/*
mode:  0://不固定节点   1://只固定起点   2://只固定终点   3://固定起点和终点
type:  0:不闭合轨迹   1:闭合轨迹   
*/
std::vector<int> TspSearch::findShortestPath(std::vector<int> points, int mode, int type)
{
	std::vector<int> tsppath;
	if(!solver().isinit_)
	{
		emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: tsp: not init!");
        return tsppath;
	}
	int nodesize = points.size();
	indexpath_.clear();
	for(int i=0;i<nodesize;i++)
	{
		indexpath_.push_back(std::pair<int,int>(i,points[i]));
	}
	if(nodesize == 2)//只有tsp点，算法退化为单点规划
	{
		extenedpth();
		return points;
	}
	graph_.resize(nodesize);
	for(int i=0;i<nodesize;i++)
    {
        graph_[i].resize(nodesize);
		for(int j=0;j<nodesize;j++)
        {
			graph_[i][j] = 100000000;
        }
	}
	#pragma omp parallel for//num_threads(5)
    for(int i=0;i<nodesize;i++)
    {
		//#pragma omp parallel num_threads(3)
		{
		
        for(int j=0;j<nodesize;j++)
        {
			solver().findShortestPath(points[i],points[j],graph_[i][j]);
			//graph_[i][j] = solver().length_;
        }	
		}
    }

	int minid = 0, maxid = nodesize - 1;
	switch(mode)
    {
		case 0://不固定节点
		{
			break;
		}
		case 1://只固定起点
		{
			minid ++;
			break;
		}
		case 2://只固定终点
		{
			maxid --;
			break;
		}
		case 3://固定起点和终点
		{
			minid ++;
			maxid --;
			break;
		}
		default:
		{
			emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: tsp: wrong mode!");
        	return tsppath;
		}
    }
	
	tsppath = points;
	if(minid >= maxid)
	{
		emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: tsp: do not need plan!");
        return tsppath;
	}
	//开始tsp排序
	path_length_ = getlength(indexpath_, type);
	for(int i=0;i<indexpath_.size();i++)
	{
		//ROS_INFO("before tsp #<%d %d>",indexpath_[i].first,indexpath_[i].second);
	}
	//ROS_INFO("before tsp path_length_:%.2f",path_length_);

	if(path_length_ > 10000000000.0)
	{
		emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "route_planner: tsp: have alone node!");
		tsppath.clear();
        return tsppath;
	}
	// for(int i=0;i<100;i++)
	// {
	// 	std::vector<std::pair<int, int> > tmppath = indexpath_;
	// 	int j=tmppath.size()-1;
	// 	//for(int j=tmppath.size()-1;j >= 0;j--)
	// 	{
	// 		//srand((unsigned)time(NULL));
	// 		int swap1 = (int)(rand()%(j+1 ) );
	// 		std::pair<int,int> tmp = tmppath[swap1];	tmppath[swap1] = tmppath[j];	tmppath[j] = tmp;
	// 	}
	// 	double newlength = getlength(tmppath,type);
	// 	double df = newlength - path_length_; 
	// 	ROS_INFO("%d  %.2f    %.2f %.2f",i,df,newlength,path_length_);
	// 	if(df<0 )//|| (exp(-df / T_)>((double)(rand()%10))/100.0) )
	// 	{  //接受准则
	// 		indexpath_ = tmppath;
	// 		path_length_ = newlength;
	// 	} 
	// }
	emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "before tsp path_length_:%.2f",path_length_);
	srand((unsigned)time(NULL));
	for(int i=0;i < L_;i++)
	{    //退火过程 
		//srand((unsigned)time(NULL));
		int swap1 = (int)(rand()%(maxid - minid+1 ) ) + minid;
		int swap2 = (int)(rand()%(maxid - minid+1 ) ) + minid;
		if(swap1 == swap2)
			continue;	
		if(swap1 > swap2){
			int temp = swap2; swap2 = swap1; swap1 = temp;
		} 
		std::vector<std::pair<int, int> > tmppath = indexpath_;
		//二变换法
		while(swap1 < swap2)
		{ 
			std::pair<int,int> tmp = tmppath[swap1];	tmppath[swap1] = tmppath[swap2];	tmppath[swap2] = tmp;
			swap1++;
			swap2--;
		}
		double newlength = getlength(tmppath,type);
		double df = newlength - path_length_; 
		if(df<0 )//|| (exp(-df / T_)>((double)(rand()%10))/100.0) )
		{  //接受准则
			indexpath_ = tmppath;
			path_length_ = newlength;
		} 
		//三变换法
		//swap1 < swap2 < swap3
		/*
		int swap3 = (int)(rand()%(maxid - minid+1 ) ) + minid;
		if(swap1 == swap3 || swap2 == swap3)
			continue;
		if(swap3 < swap1){
			int temp = swap3; swap3 = swap1; swap1 = temp; //swap2 = temp;
		} 
		else if(swap3 < swap2)
		{
			int temp = swap2; swap2 = swap3; swap3 = temp;
		}
		//将swap1和swap2之间的点添加到swap3后面
		tmppath.clear();
		for(int i=0;i<swap1;i++)
			tmppath.push_back(indexpath_[i]);
		for(int i=swap2+1;i<=swap3;i++)
			tmppath.push_back(indexpath_[i]);
		for(int i=swap1;i<=swap2;i++)
			tmppath.push_back(indexpath_[i]);
		for(int i=swap3+1;i<indexpath_.size();i++)
			tmppath.push_back(indexpath_[i]);
		double newlength = getlength(tmppath,type);
		double df = newlength - path_length_; 
		if(df<0 )//|| (exp(-df / T_)>((double)(rand()%10))/100.0) )
		{  //接受准则
			indexpath_ = tmppath;
			path_length_ = newlength;
		} 
		*/
		
		T_ = T_*AT_;
		if(T_ < E_)
			break;
	}
	extenedpth();
	tsppath.clear();
	for(int i=0;i<indexpath_.size();i++)
	{
		tsppath.push_back(indexpath_[i].second);
		//ROS_INFO("after tsp #<%d %d>",indexpath_[i].first,indexpath_[i].second);
	}
	emitAlgorithmLog(log_, LogLevel::Info, GP_SOURCE_LOCATION, "after tsp path_length_:%.2f",path_length_);
	return tsppath;
}
double TspSearch::getlength(std::vector<std::pair<int, int> > points, int type)
{
	// if(swap1 < 0 || swap1 >= points.size())
	// 	return 1000000000000.0;
	// if(swap2 < 0 || swap2 >= points.size())
	// 	return 1000000000000.0;

	double length = 0.0;
	for(int i = 1;i<points.size();i++)
	{
		//ROS_INFO("tsp:#%d: (%d -> %d) %.2f",i,indexpath_[i-1].first,indexpath_[i].first,graph_[indexpath_[i-1].first][indexpath_[i].first]);
		length += graph_[points[i-1].first][points[i].first];
	}
	if(type == 1)
		length += graph_[points[points.size() - 1].first][points[0].first];
	return length;
}

}  // namespace gp_core
