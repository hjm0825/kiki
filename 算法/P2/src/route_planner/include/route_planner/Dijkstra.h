#ifndef DIJKSTRA_H_
#define DIJKSTRA_H_

#include<iostream>
#include<string>
#include <vector>
using namespace std;

/*
本程序是使用Dijkstra算法实现求解最短路径的问题
采用的邻接矩阵来存储图
*/
//记录起点到每个顶点的最短路径的信息
struct Dis {
    //string path;
    vector<int> path;
    double value;
    bool visit;
    Dis() {
        visit = false;
        value = 0.0;
        //path = "";
    }
};
struct Vex {
    //string path;
     float x;
     float y;
};
class Graph_DG {
public:
    int vexnum;   //图的顶点个数
    int edge;     //图的边数
    vector<vector<double> > arc;   //邻接矩阵
    vector<Dis> dis;   //记录各个顶点最短路径的信息
    Vex *vex;
    bool isdirect;
    double current_yaw;
    int chassistype_;
public:
    //构造函数
    Graph_DG(int vexnum, int edge, bool direct = false);
    //析构函数
    ~Graph_DG();
    // 判断我们每次输入的的边的信息是否合法
    //顶点从1开始编号
    bool add_edge(int start, int end, double weight);
    bool change_edge(int start, int end, double weight);
    //打印邻接矩阵
    void print();
    //求最短路径
    void Dijkstra(int begin, int end);
    //打印最短路径
    void print_path(int begin, int end);

    void init_planner();
    void set_vex(Vex *);

    vector<int> path;
};
#endif