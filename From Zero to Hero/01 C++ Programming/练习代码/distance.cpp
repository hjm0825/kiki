#include <iostream>
int main() {
    double current_x =4.5;
    double target_x =3;
    double current_y =1;
    double target_y =3; 
    double offset_x = target_x - current_x;
    double offset_y = target_y - current_y;
    double distance_squared = offset_x * offset_x + offset_y * offset_y;
    std::cout << "distance_squared = " << distance_squared << "m^2" << '\n';
}